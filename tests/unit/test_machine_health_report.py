"""MCAP-1 — the machine health reporter (``scripts/machine_health_report.py``).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-1 (task
4489).

Hermetic. Each test gives the readings, the clock, the env file and the
transport, so no test reads this machine or reaches a network. The rules:

* **Numbers only.** :func:`collect` with a hostile process list and a
  hostile path gives numbers, the closed OS word, the label and the version.
  Nothing else leaves (``TestNumbersOnly``).
* **The bounds.** The copies of the server bounds equal ``agent_oauth``, and
  the payload passes the edge schema and the route model (``TestTheBounds``).
* **Token rule 1.** A POSIX env file wider than 600 is refused, and the
  script never changes the mode (``TestTokenRuleOne``).
* **Token rule 2.** On Windows, the env file must be in
  ``%APPDATA%\\Metorite``, with an ACL that names only the user. The path and
  the ACL are mocked (``TestTokenRuleTwo``).
* **Token rule 3.** No log line, error text or ``--debug`` line holds the
  token, on each failure path (``TestTokenRuleThree``, ``caplog`` and
  ``capsys``).
* **Token rule 4.** One JSON-RPC ``tools/call`` of ``report_box_health``,
  a bearer header, a timeout of 10 s, no redirect, and at most one try in a
  minute (``TestTokenRuleFour``).
* **The label** (§3.12.19, "The label": ``TestTheLabel``).
* **The install helpers** hold no token, no path to a token value and no
  ``--token``, and never name the table (``TestTheHelpers``).

Run::

    uv run pytest tests/unit/test_machine_health_report.py -q
"""

from __future__ import annotations

import http.server
import importlib.util
import inspect
import io
import json
import logging
import os
import plistlib
import re
import ssl
import stat
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "machine_health_report.py"
_HELPERS = _REPO / "scripts" / "machine_health"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("machine_health_report", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["machine_health_report"] = module
    spec.loader.exec_module(module)
    return module


mhr = _load()
#: LIMIT-1b. The real reader of ``machine.env``, before the autouse fixture
#: replaces it.
_READ_MACHINE_HOST = mhr.read_machine_host

#: A token in the shape of ``agent_tokens.new_box_token``.
TOKEN = "mbt_" + "S3cr3tT0k3n" * 4
URL = "https://mcp.metorite.test/mcp"
NOW = 1_764_500_000.0  # 2025-11-30T10:53:20Z: a fixed clock
MIB = 1024 * 1024

HOSTILE_NAMES = (
    "claude",
    "CLAUDE.EXE ",
    "/home/alice/secret-project/run.sh --token=mbt_leak",
    "python3 /srv/payroll/export.py",
    "evil\nname\x1b[31m",
    "C:\\Users\\alice\\Documents\\salary.xlsx",
    "node",
)
HOSTILE_PATH = "/home/alice/Secret Project"


@pytest.fixture(autouse=True)
def _clean_secrets() -> Iterator[None]:
    mhr._SECRETS.clear()
    yield
    mhr._SECRETS.clear()


@pytest.fixture(autouse=True)
def _no_machine_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """LIMIT-1b. No test reads the ``machine.env`` or the limit state of this
    machine: the host name is unset, and the state file is absent."""
    monkeypatch.setattr(mhr, "read_machine_host", lambda environ=None: None)
    monkeypatch.setenv(mhr.LIMIT_STATE_ENV, str(tmp_path / "no-limit-state.json"))
    monkeypatch.setenv(mhr.IDLE_REPORT_ENV, str(tmp_path / "no-idle-work.tsv"))
    monkeypatch.delenv("METORITE_HOST", raising=False)


def _reading(**over: Any) -> Any:
    base = dict(
        os_word="linux",
        host_name="alice@corp.example",
        mem_total_bytes=32 * 1024 * MIB,
        mem_free_bytes=4000 * MIB,
        cpu_count=16,
        cpu_busy=500.0,
        cpu_total=1000.0,
        cpu_pct_now=12.34,
        load_1m=1.234,
        disk_path=HOSTILE_PATH,
        disk_total_bytes=500_000 * MIB,
        disk_free_bytes=200_000 * MIB,
        disk_busy_ms={"/dev/mapper/alice-secret": 1000.0, "sda": 5000.0},
        processes=HOSTILE_NAMES,
    )
    base.update(over)
    return mhr.Reading(**base)


def _payload(**over: Any) -> dict[str, Any]:
    return mhr.collect(_reading(**over), {}, now=NOW, label="VJ PC")


# ── Numbers only ────────────────────────────────────────────────────────────


class TestNumbersOnly:
    """The hostile fixture of §3.12.19: only numbers and closed words leave."""

    def test_a_hostile_process_list_and_path_leave_only_numbers(self) -> None:
        reading = _reading()
        payload = mhr.collect(
            reading, {}, now=NOW, label=mhr.choose_label(None, reading.host_name, "linux")
        )
        text = json.dumps(payload)
        for leak in (
            "alice",
            "secret",
            "Secret",
            "token",
            "mbt_",
            "payroll",
            "salary",
            "/home",
            "C:\\",
            "mapper",
            "evil",
            "run.sh",
            "corp.example",
            "node",
        ):
            assert leak not in text, leak
        words = set(mhr.OS_WORDS) | {mhr.REPORTER_VERSION}
        for key, value in payload.items():
            if isinstance(value, str):
                assert value in words, (key, value)
            else:
                assert value is None or (type(value) in (int, float)), (key, value)
        # The host name holds "@", so the label is the OS word.
        assert payload["host_label"] == "linux"
        assert payload["sessions"] == 2

    def test_the_keys_are_keys_of_the_tool(self) -> None:
        from agent_edge import tools

        assert set(_payload()) <= set(tools.BOX_HEALTH_BODY_KEYS)
        for key in (
            "account_note",
            "leases",
            "idle_counts",
            "sign_in_state",
            "account_state",
            "quota_state",
            "ci_lane_busy",
        ):
            assert key not in _payload(), key

    def test_the_fake_psutil_reading_keeps_names_on_the_machine(self) -> None:
        """The psutil reader passes the names to collect, and collect keeps
        only their count of sessions."""

        def refused() -> str:
            raise PermissionError("a process of another user")

        procs = [
            SimpleNamespace(info={"name": n}, exe=refused, cmdline=lambda: ["claude"])
            for n in HOSTILE_NAMES
        ]
        fake = SimpleNamespace(
            virtual_memory=lambda: SimpleNamespace(total=8 * 1024 * MIB, available=1024 * MIB),
            disk_usage=lambda path: SimpleNamespace(total=100_000 * MIB, free=40_000 * MIB),
            cpu_times=_FakeTimes(),
            disk_io_counters=lambda perdisk: {"nvme0n1": SimpleNamespace(busy_time=900)},
            process_iter=lambda attrs: iter(procs),
            cpu_count=lambda logical: 8,
        )
        reading = mhr.read_with_psutil(fake, "linux", HOSTILE_PATH, sleep=lambda s: None)
        payload = mhr.collect(reading, {}, now=NOW, label="box")
        assert payload["sessions"] == 2 and payload["cpu_count"] == 8
        assert payload["mem_total_mb"] == 8192 and payload["mem_free_mb"] == 1024
        assert payload["disk_total_mb"] == 100_000 and payload["disk_free_mb"] == 40_000
        assert payload["cpu_pct"] == 50.0
        assert "nvme0n1" not in json.dumps(payload) and "alice" not in json.dumps(payload)

    def test_the_proc_reader_of_linux(self, tmp_path: Path) -> None:
        """With no psutil, Linux reads /proc. A fake /proc gives the numbers."""
        root = tmp_path / "proc"
        root.mkdir()
        (root / "meminfo").write_text(
            "MemTotal:       16384000 kB\nMemFree:  1 kB\nMemAvailable:    4096000 kB\n",
            encoding="utf-8",
        )
        (root / "stat").write_text(
            "cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 1 1 1\n", encoding="utf-8"
        )
        (root / "diskstats").write_text(
            "   8       0 sda 1 2 3 4 5 6 7 8 9 4321 11\n", encoding="utf-8"
        )
        (root / "loadavg").write_text("0.75 0.50 0.25 1/100 999\n", encoding="utf-8")
        for pid, name, cmdline in (
            (1, "systemd", b"/sbin/init"),
            (2, "claude", b"claude\x00--resume\x00abc"),
            (3, "bash /home/alice/x", b"bash"),
            # An Electron child of a desktop build: not a session.
            (4, "claude", b"/opt/Claude/claude\x00--type=renderer"),
        ):
            (root / str(pid)).mkdir()
            (root / str(pid) / "comm").write_text(name + "\n", encoding="utf-8")
            (root / str(pid) / "cmdline").write_bytes(cmdline)
        reading = mhr.read_from_proc(root=root, disk_path=str(tmp_path), sleep=lambda s: None)
        assert reading.mem_total_bytes == 16384000 * 1024
        assert reading.mem_free_bytes == 4096000 * 1024
        assert (reading.cpu_busy, reading.cpu_total) == (200.0, 1000.0)
        assert reading.disk_busy_ms == {"sda": 4321.0}
        assert reading.load_1m == 0.75
        payload = mhr.collect(reading, {}, now=NOW, label="box")
        assert payload["sessions"] == 1 and payload["mem_free_mb"] == 4000
        assert "alice" not in json.dumps(payload)


class _FakeTimes:
    """``psutil.cpu_times``: a busy share of 50 percent between two calls."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> Any:
        self.calls += 1
        busy = 100.0 * self.calls
        values = {
            "user": busy,
            "system": 0.0,
            "idle": busy,
            "iowait": 0.0,
            "guest": 0.0,
            "guest_nice": 0.0,
        }
        return SimpleNamespace(_asdict=lambda: dict(values))


# ── The bounds ──────────────────────────────────────────────────────────────


class TestTheBounds:
    def test_the_copies_equal_the_one_copy(self) -> None:
        from acb_auth import agent_oauth
        from agent_edge import tools

        assert mhr.MB_MAX == agent_oauth.BOX_MB_MAX
        assert mhr.LOAD_MAX == agent_oauth.BOX_LOAD_MAX
        assert mhr.SESSIONS_MAX == agent_oauth.BOX_SESSIONS_MAX
        assert mhr.CPU_COUNT_MIN == agent_oauth.BOX_CPU_COUNT_MIN
        assert mhr.CPU_COUNT_MAX == agent_oauth.BOX_CPU_COUNT_MAX
        assert mhr.PCT_MAX == agent_oauth.BOX_PCT_MAX
        assert mhr.OS_WORDS == agent_oauth.BOX_OS_WORDS
        assert mhr.HOST_LABEL_MAX == agent_oauth.BOX_HOST_LABEL_MAX
        assert mhr.REPORTER_VERSION_MAX == agent_oauth.BOX_REPORTER_VERSION_MAX
        assert mhr.TEXT_REFUSED_CATEGORIES == agent_oauth.BOX_TEXT_REFUSED_CATEGORIES
        # LIMIT-1b: the copies of the limit bounds.
        assert mhr.LIMIT_KINDS == agent_oauth.BOX_LIMIT_KINDS
        assert mhr.LIMITS_MAX == agent_oauth.BOX_LIMITS_MAX
        assert mhr.LIMIT_LANES_MAX == agent_oauth.BOX_LIMIT_LANES_MAX
        assert mhr.LIMIT_LANE_MAX == agent_oauth.BOX_LIMIT_LANE_MAX
        assert mhr.LIMIT_LANE_REFUSED == agent_oauth.BOX_LIMIT_LANE_REFUSED
        assert mhr.LIMIT_TIME_PATTERN == agent_oauth.BOX_LIMIT_TIME_PATTERN
        assert mhr.ACCOUNT_MASKED_PATTERN == agent_oauth.BOX_ACCOUNT_MASKED_PATTERN
        assert mhr.LIMIT_STATE_MAX_AGE_S == agent_oauth.BOX_LIMIT_FRESH_S
        # FLEET-8: the copies of the account rules.
        assert mhr.ACCOUNTS_MAX == agent_oauth.BOX_ACCOUNTS_MAX
        assert mhr.ACCOUNT_ID_PATTERN == agent_oauth.BOX_ACCOUNT_ID_PATTERN
        assert mhr.ACCOUNT_PLAN_PATTERN == agent_oauth.BOX_ACCOUNT_PLAN_PATTERN
        assert mhr.ACCOUNT_PROVIDERS == agent_oauth.BOX_ACCOUNT_PROVIDERS
        assert mhr.ACCOUNT_USAGE_ERRORS == agent_oauth.BOX_ACCOUNT_USAGE_ERRORS
        assert set(mhr.HUB_USAGE_ERROR_WORDS.values()) <= set(mhr.ACCOUNT_USAGE_ERRORS)
        assert 1 <= len(mhr.REPORTER_VERSION) <= mhr.REPORTER_VERSION_MAX
        assert tools.REPORT_BOX_HEALTH.name == mhr.TOOL

    def test_the_payload_passes_the_edge_and_the_route(self) -> None:
        pytest.importorskip("gateway.routes.box_health")
        from agent_edge import tools
        from gateway.routes import box_health

        arguments = mhr.rpc_body(_payload())["params"]["arguments"]
        tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, arguments)
        box_health.BoxHealthIn.model_validate(arguments)

    @pytest.mark.parametrize(
        "over,key",
        [
            ({"mem_total_bytes": 12 * 10**15}, "mem_total_mb"),
            ({"mem_free_bytes": -5}, "mem_free_mb"),
            ({"disk_total_bytes": float("inf")}, "disk_total_mb"),
            ({"cpu_count": 2048}, "cpu_count"),
            ({"cpu_count": 0}, "cpu_count"),
            ({"cpu_count": True}, "cpu_count"),
            ({"cpu_pct_now": 250.0, "cpu_busy": None}, "cpu_pct"),
            ({"cpu_pct_now": float("nan"), "cpu_busy": None}, "cpu_pct"),
            ({"load_1m": 5000.0}, "load_1m"),
            ({"load_1m": -1.0}, "load_1m"),
            ({"os_word": "plan9"}, "os"),
        ],
    )
    def test_a_value_out_of_its_bound_goes_as_null(self, over: dict[str, Any], key: str) -> None:
        payload = _payload(**over)
        assert payload[key] is None
        assert key not in mhr.rpc_body(payload)["params"]["arguments"]

    def test_the_load_is_null_on_windows(self) -> None:
        payload = mhr.collect(_reading(os_word="windows", load_1m=0.0), {}, now=NOW, label="VJ PC")
        assert payload["load_1m"] is None and payload["os"] == "windows"

    def test_the_cpu_use_covers_the_last_minute(self) -> None:
        state = {"cpu": [400.0, 800.0, NOW - 60]}
        payload = mhr.collect(_reading(cpu_busy=500.0, cpu_total=1000.0), state, now=NOW, label="x")
        assert payload["cpu_pct"] == 50.0
        stale = {"cpu": [400.0, 800.0, NOW - 3600]}
        assert mhr.collect(_reading(), stale, now=NOW, label="x")["cpu_pct"] == 12.3

    def test_the_peaks_cover_15_minutes(self) -> None:
        state = {
            "samples": [
                [NOW - 2000, 10, 99.0],
                [NOW - 600, 3000, 70.0],
                [NOW - 60, 3500, 20.0],
                ["bad"],
                [NOW - 30, True, "x"],
            ]
        }
        payload = mhr.collect(_reading(cpu_busy=None), state, now=NOW, label="x")
        assert payload["mem_free_min_15m_mb"] == 3000
        assert payload["cpu_pct_peak_15m"] == 70.0
        after = mhr.remember(state, _reading(), payload, now=NOW)
        assert [s[0] for s in after["samples"]] == [NOW - 600, NOW - 60, NOW - 30, NOW]
        assert after["cpu"] == [500.0, 1000.0, NOW]
        many = {"samples": [[NOW - i, 1, 1.0] for i in range(200)]}
        assert len(mhr.remember(many, _reading(), payload, now=NOW)["samples"]) == mhr.SAMPLES_MAX

    def test_disk_busy_is_the_busiest_disk(self) -> None:
        state = {"disk": {"at": NOW - 60, "busy": {"sda": 1000.0, "sdb": 0.0}}}
        reading = _reading(disk_busy_ms={"sda": 31000.0, "sdb": 6000.0, "new": 5.0})
        assert mhr.collect(reading, state, now=NOW, label="x")["disk_busy_pct"] == 50.0
        assert mhr.collect(reading, {}, now=NOW, label="x")["disk_busy_pct"] is None
        assert (
            mhr.collect(_reading(disk_busy_ms={}), state, now=NOW, label="x")["disk_busy_pct"]
            is None
        )


# ── The label (§3.12.19, "The label") ───────────────────────────────────────


class TestTheLabel:
    def test_the_env_label_comes_first(self) -> None:
        assert mhr.choose_label("  VJ PC ", "ingenuity", "windows") == "VJ PC"

    def test_the_host_name_when_it_is_plain(self) -> None:
        assert mhr.choose_label(None, "metorite-home", "linux") == "metorite-home"
        assert mhr.choose_label("", "metorite-home", "linux") == "metorite-home"

    @pytest.mark.parametrize(
        "host", ["CORP\\alice", "alice@laptop", "a/b", "", "x" * 61, "bad\x07host"]
    )
    def test_else_the_os_word(self, host: str) -> None:
        assert mhr.choose_label(None, host, "macos") == "macos"

    def test_a_bad_env_label_falls_back(self) -> None:
        assert mhr.choose_label("VJ\nPC", "metorite-home", "linux") == "metorite-home"
        assert mhr.choose_label("x" * 61, "a@b", "linux") == "linux"

    @pytest.mark.parametrize(
        "spoof",
        [
            "VJ\u202ePC",  # a right-to-left override
            "\u200bVJ PC",  # a zero-width space
            "VJ PC\ufeff",  # a zero-width no-break space
            "VJ\u00adPC",  # a soft hyphen
            "VJ\u2066PC\u2069",  # a bidi isolate
            "VJ\U000e0001PC",  # a language tag, above U+FFFF
        ],
    )
    def test_a_format_character_is_refused_too(self, spoof: str) -> None:
        """A format character (Cf) can make one label look like another on
        the map. The label refuses it, as it refuses a control character."""
        assert mhr.text_refused(spoof)
        assert mhr.choose_label(spoof, "metorite-home", "linux") == "metorite-home"
        assert mhr.choose_label(None, spoof, "linux") == "linux"
        payload = mhr.collect(_reading(), {}, now=NOW, label=spoof)
        assert payload["host_label"] == "linux"
        assert not mhr.text_refused("VJ PC") and not mhr.text_refused("Büro-PC 2")


# ── Sessions: null when unknown, and never the desktop app ─────────────────

#: The Claude desktop app on Windows (MSIX): one main process and seven
#: Electron children. None is an agent session.
_DESKTOP_EXE = (
    "C:\\Program Files\\WindowsApps\\Claude_0.14.10.0_x64__pzs8sxrjxfjjc\\app\\claude.exe"
)
_WINDOWS_DESKTOP = [
    mhr.Proc("claude.exe", _DESKTOP_EXE, (_DESKTOP_EXE,)),
    *[
        mhr.Proc(
            "claude.exe",
            _DESKTOP_EXE,
            ("claude.exe", f"--type={kind}", "--user-data-dir=C:\\Users\\alice\\AppData"),
        )
        for kind in (
            "gpu-process",
            "utility",
            "utility",
            "renderer",
            "renderer",
            "renderer",
            "crashpad-handler",
        )
    ],
]


class TestSessions:
    def test_no_process_list_sends_sessions_null(self, tmp_path: Path) -> None:
        """§3.12.19 rule 3: a value that the box does not know is null, never
        zero. The standard-library reader has no process list."""
        payload = _payload(processes=None)
        assert payload["sessions"] is None
        assert "sessions" not in mhr.rpc_body(payload)["params"]["arguments"]
        reading = mhr.read_from_stdlib("windows", str(tmp_path))
        assert reading.processes is None
        assert mhr.collect(reading, {}, now=NOW, label="x")["sessions"] is None
        # An empty list is a known zero.
        assert _payload(processes=[])["sessions"] == 0

    def test_the_desktop_app_is_not_a_session(self) -> None:
        """The fixture of a Windows PC and a Mac with the desktop app and the
        command line tool. Only the tool counts."""
        cli_exe = "C:\\Users\\alice\\.local\\bin\\claude.exe"
        cli = [
            mhr.Proc("claude.exe", cli_exe, ("claude", "--resume")),
            mhr.Proc("claude.exe", cli_exe, ("claude",)),
            mhr.Proc("claude", "/Users/alice/.local/bin/claude", ("claude", "-p", "hi")),
        ]
        desktop = [
            *_WINDOWS_DESKTOP,
            # The older per-user install of the desktop app on Windows.
            mhr.Proc(
                "claude.exe",
                "C:\\Users\\alice\\AppData\\Local\\AnthropicClaude\\app-0.9.3\\claude.exe",
                ("claude.exe",),
            ),
            # The macOS app: its main process is "Claude", in its bundle.
            mhr.Proc("Claude", "/Applications/Claude.app/Contents/MacOS/Claude"),
            mhr.Proc("Claude"),
            mhr.Proc("claude", "/Applications/Claude.app/Contents/Resources/claude"),
        ]
        assert len(_WINDOWS_DESKTOP) == 8
        assert [mhr.is_session(p) for p in cli] == [True, True, True]
        assert not any(mhr.is_session(p) for p in desktop)
        payload = _payload(processes=[*desktop, *cli])
        assert payload["sessions"] == 3
        text = json.dumps(payload)
        for leak in ("WindowsApps", "alice", "--type", "Claude.app", "resume"):
            assert leak not in text, leak

    def test_the_psutil_reader_reads_path_and_command_line_for_a_session_name_only(
        self,
    ) -> None:
        asked: list[str] = []

        def proc(name: str, exe: str, cmdline: list[str]) -> Any:
            def read_exe() -> str:
                asked.append(name)
                return exe

            return SimpleNamespace(info={"name": name}, exe=read_exe, cmdline=lambda: cmdline)

        procs = [
            proc("claude.exe", _WINDOWS_DESKTOP[1].exe, ["claude.exe", "--type=renderer"]),
            proc("claude.exe", "C:\\Users\\a\\.local\\bin\\claude.exe", ["claude"]),
            proc("chrome.exe", "C:\\chrome.exe", ["chrome", "--type=renderer"]),
        ]
        fake = SimpleNamespace(
            virtual_memory=lambda: SimpleNamespace(total=8 * 1024 * MIB, available=1024 * MIB),
            disk_usage=lambda path: SimpleNamespace(total=1000 * MIB, free=500 * MIB),
            cpu_times=_FakeTimes(),
            disk_io_counters=lambda perdisk: {},
            process_iter=lambda attrs: iter(procs),
            cpu_count=lambda logical: 4,
        )
        reading = mhr.read_with_psutil(fake, "windows", "C:\\", sleep=lambda s: None)
        assert asked == ["claude.exe", "claude.exe"]
        assert mhr.collect(reading, {}, now=NOW, label="x")["sessions"] == 1

    def test_a_prompt_that_holds_the_flag_is_still_a_session(self, tmp_path: Path) -> None:
        """Fix round 2: an ARGUMENT that starts with ``--type=`` marks an
        Electron child. The same text inside a prompt does not."""
        cli = "/Users/alice/.local/bin/claude"
        prompt = mhr.Proc("claude", cli, ("claude", "-p", "add a --type= flag to the parser"))
        child = mhr.Proc("claude", cli, ("claude", "--type=renderer"))
        assert mhr.is_session(prompt) and not mhr.is_session(child)
        assert _payload(processes=[prompt, child])["sessions"] == 1
        # The /proc reader splits on NUL, as the kernel stores the arguments.
        root = tmp_path / "proc"
        (root / "7").mkdir(parents=True)
        (root / "7" / "comm").write_text("claude\n", encoding="utf-8")
        (root / "7" / "cmdline").write_bytes(b"claude\x00-p\x00add a --type= flag\x00")
        assert mhr._proc_argv(root / "7") == ("claude", "-p", "add a --type= flag")


# ── psutil: a missing one says so on Windows and macOS (fix round 2) ────────


class TestTheMissingPsutil:
    def _read(self, word: str) -> Any:
        return mhr.read_machine(
            word,
            load_psutil=lambda: None,
            from_proc=lambda disk_path: mhr.Reading(os_word="linux", processes=[]),
            from_stdlib=lambda w, disk: mhr.Reading(os_word=w),
        )

    @pytest.mark.parametrize(
        "word,command",
        [
            ("windows", "py -3 -m pip install --user psutil"),
            ("macos", "/usr/bin/python3 -m pip install --user psutil"),
        ],
    )
    def test_one_warning_names_the_install(
        self, word: str, command: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="machine_health_report")
        reading = self._read(word)
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert warnings[0].getMessage() == (
            "psutil is not installed, so the report holds no memory, no CPU use and"
            f" no sessions. Install it: {command}"
        )
        payload = mhr.collect(reading, {}, now=NOW, label="x")
        assert payload["mem_total_mb"] is None and payload["sessions"] is None

    def test_linux_reads_proc_and_stays_silent(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="machine_health_report")
        assert self._read("linux").os_word == "linux"
        assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    def test_psutil_present_is_silent(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="machine_health_report")
        fake = SimpleNamespace(
            virtual_memory=lambda: SimpleNamespace(total=8 * 1024 * MIB, available=1024 * MIB),
            disk_usage=lambda path: SimpleNamespace(total=1000 * MIB, free=500 * MIB),
            cpu_times=_FakeTimes(),
            disk_io_counters=lambda perdisk: {},
            process_iter=lambda attrs: iter([]),
            cpu_count=lambda logical: 4,
        )
        reading = mhr.read_machine("macos", load_psutil=lambda: fake)
        assert reading.mem_total_bytes == 8 * 1024 * MIB
        assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []

    def test_the_short_dry_run_flag(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """The install steps run ``-n``: an XML comment cannot hold ``--``."""
        code = mhr.main(
            ["-n"],
            word="linux",
            env=tmp_path / "none.env",
            state_file=tmp_path / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            sender=lambda *a: "",
        )
        assert code == mhr.EXIT_OK
        printed = json.loads(capsys.readouterr().out)
        for key in ("mem_total_mb", "cpu_pct", "sessions"):
            assert key in printed, key


# ── Token rule 1: the POSIX mode ────────────────────────────────────────────


def _env_file(folder: Path, *, extra: str = "") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "machine-health.env"
    path.write_text(
        f"# the reporter\nMETORITE_MCP_URL={URL}\nMETORITE_BOX_TOKEN={TOKEN}\n"
        f'MACHINE_LABEL="VJ PC"\nOTHER=ignored\n{extra}',
        encoding="utf-8",
    )
    return path


class TestTokenRuleOne:
    @pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o700, 0o660, 0o666, 0o610])
    def test_a_mode_wider_than_600_is_refused(self, tmp_path: Path, mode: int) -> None:
        path = _env_file(tmp_path)
        with pytest.raises(mhr.Refusal) as refused:
            mhr.read_env(path, "linux", mode=mode)
        assert "wider than 600" in str(refused.value)
        assert TOKEN not in str(refused.value)

    @pytest.mark.parametrize("mode", [0o600, 0o400])
    def test_600_or_narrower_reads_the_file(self, tmp_path: Path, mode: int) -> None:
        env = mhr.read_env(_env_file(tmp_path), "macos", mode=mode)
        assert env == {
            "METORITE_MCP_URL": URL,
            "METORITE_BOX_TOKEN": TOKEN,
            "MACHINE_LABEL": "VJ PC",
        }

    def test_the_script_never_changes_the_mode(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def no_chmod(*args: Any, **kwargs: Any) -> None:
            raise AssertionError("the script ran a chmod")

        monkeypatch.setattr(mhr.os, "chmod", no_chmod)
        monkeypatch.setattr(Path, "chmod", no_chmod)
        with pytest.raises(mhr.Refusal):
            mhr.read_env(_env_file(tmp_path), "linux", mode=0o644)
        assert "chmod" not in _SCRIPT.read_text(encoding="utf-8").replace("chmod 600", "").replace(
            "run a chmod", ""
        )

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
    def test_the_real_mode_of_a_file(self, tmp_path: Path) -> None:
        path = _env_file(tmp_path)
        path.chmod(0o644)
        with pytest.raises(mhr.Refusal):
            mhr.read_env(path, "linux")
        path.chmod(0o600)
        assert mhr.read_env(path, "linux")["MACHINE_LABEL"] == "VJ PC"


# ── Token rule 2: the Windows ACL, with a mocked path ───────────────────────

USER = "S-1-5-21-1111111111-2222222222-3333333333-1001"
ONLY_USER = [("A", "OICI", USER)]


def _acl(by_path: dict[str, Any]) -> Any:
    def read(path: str) -> Any:
        return by_path[Path(path).name]

    return read


class TestTokenRuleTwo:
    def _paths(self, tmp_path: Path) -> tuple[str, Path]:
        appdata = tmp_path / "AppData" / "Roaming"
        return str(appdata), _env_file(appdata / "Metorite")

    def test_an_acl_that_names_only_the_user_passes(self, tmp_path: Path) -> None:
        appdata, path = self._paths(tmp_path)
        env = mhr.read_env(
            path,
            "windows",
            appdata=appdata,
            read_aces=_acl({"Metorite": ONLY_USER, "machine-health.env": ONLY_USER}),
            user_sid=lambda: USER,
        )
        assert env["MACHINE_LABEL"] == "VJ PC"

    @pytest.mark.parametrize(
        "folder,file",
        [
            ([*ONLY_USER, ("A", "OICI", "SY")], ONLY_USER),
            ([*ONLY_USER, ("A", "OICI", "BA")], ONLY_USER),
            (ONLY_USER, [*ONLY_USER, ("A", "", "WD")]),
            (ONLY_USER, [*ONLY_USER, ("A", "ID", "BU")]),
            (ONLY_USER, [*ONLY_USER, ("A", "", "S-1-5-21-9-9-9-1002")]),
            (None, ONLY_USER),
            (ONLY_USER, None),
        ],
    )
    def test_an_acl_that_names_more_is_refused(
        self, tmp_path: Path, folder: Any, file: Any
    ) -> None:
        appdata, path = self._paths(tmp_path)
        with pytest.raises(mhr.Refusal) as refused:
            mhr.read_env(
                path,
                "windows",
                appdata=appdata,
                read_aces=_acl({"Metorite": folder, "machine-health.env": file}),
                user_sid=lambda: USER,
            )
        assert "names more than you" in str(refused.value)
        assert TOKEN not in str(refused.value)

    def test_a_deny_or_an_inherit_only_entry_does_not_widen(self, tmp_path: Path) -> None:
        appdata, path = self._paths(tmp_path)
        narrowed = [*ONLY_USER, ("D", "", "WD"), ("A", "OICIIO", "CO")]
        mhr.read_env(
            path,
            "windows",
            appdata=appdata,
            read_aces=_acl({"Metorite": narrowed, "machine-health.env": ONLY_USER}),
            user_sid=lambda: USER,
        )

    def test_the_file_must_be_in_the_metorite_folder(self, tmp_path: Path) -> None:
        appdata = tmp_path / "AppData" / "Roaming"
        path = _env_file(tmp_path / "Elsewhere")
        with pytest.raises(mhr.Refusal) as refused:
            mhr.read_env(
                path, "windows", appdata=str(appdata), read_aces=_acl({}), user_sid=lambda: USER
            )
        assert "must be in" in str(refused.value)

    def test_the_sddl_parser(self) -> None:
        sddl = f"O:{USER}D:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICIID;FA;;;{USER})(D;;FA;;;WD)"
        assert mhr.aces_of_sddl(sddl) == [
            ("A", "OICI", "SY"),
            ("A", "OICI", "BA"),
            ("A", "OICIID", USER),
            ("D", "", "WD"),
        ]
        assert mhr.aces_of_sddl("D:NO_ACCESS_CONTROL") is None
        assert mhr.aces_of_sddl(f"O:{USER}") is None
        assert mhr.aces_of_sddl("D:P") == []
        assert frozenset() == mhr.WINDOWS_ACL_ALSO_ALLOWED
        assert mhr.aces_of_sddl(f"D:(A;;FA;;;{USER})S:(AU;SA;FA;;;WD)") == [("A", "", USER)]

    @pytest.mark.parametrize(
        "sddl",
        [
            # A conditional ACE holds its own parentheses. The parser must not
            # stop there and drop the Everyone ACE after it.
            f"D:(A;;FA;;;{USER})(XA;;FA;;;WD;(Member_of {{SID(BA)}}))(A;;FA;;;WD)",
            f"D:(A;;FA;;;{USER})(A;;FA;;;SY",
            f"D:(A;;FA;;;{USER})junk(A;;FA;;;WD)",
            f"D:(A;;FA;;;{USER})(A;;FA)",
        ],
    )
    def test_a_dacl_the_parser_cannot_read_whole_is_refused(self, sddl: str) -> None:
        assert mhr.aces_of_sddl(sddl) is None
        assert not mhr.acl_names_only_the_user(mhr.aces_of_sddl(sddl), USER)

    def test_the_flags_are_read_as_two_letter_tokens(self) -> None:
        """``CIOI`` is CI and OI, not IO: the ACE gives access, so it counts."""
        assert not mhr.acl_names_only_the_user([("A", "CIOI", "WD")], USER)
        assert mhr.acl_names_only_the_user([("A", "OICIIO", "WD"), *ONLY_USER], USER)
        # An object deny or any other type counts as one that gives access.
        assert not mhr.acl_names_only_the_user([("OD", "", "WD"), *ONLY_USER], USER)
        assert mhr.acl_names_only_the_user([("D", "", "WD"), *ONLY_USER], USER)

    @pytest.mark.skipif(sys.platform != "win32", reason="the advapi32 readers")
    def test_the_windows_readers_read_a_real_folder(self, tmp_path: Path) -> None:
        """The two ctypes readers on a scratch folder. The real APPDATA is
        never read here. Python makes the scratch folder with mode 700, which
        Windows gives to SYSTEM, the administrators and the owner (``OW``).
        The rule refuses that ACL, because it names more than the user."""
        sid = mhr._windows_user_sid()
        assert re.fullmatch(r"S-1-[0-9]+(-[0-9]+)+", sid), sid
        aces = mhr._windows_read_aces(str(tmp_path))
        assert aces, aces
        for kind, _flags, who in aces:
            assert kind in ("A", "D"), aces
            assert re.fullmatch(r"S-1-[0-9]+(-[0-9]+)+|[A-Z]{2}", who), aces
        names = {ace[2] for ace in aces}
        assert sid in names or "OW" in names, aces
        if names - {sid}:
            assert not mhr.acl_names_only_the_user(aces, sid)


# ── Token rule 3: no line holds the token ───────────────────────────────────


class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _opener(answer: Any = None, *, raises: BaseException | None = None) -> Any:
    seen: list[Any] = []

    def open_(request: urllib.request.Request, timeout: float) -> Any:
        seen.append((request, timeout))
        if raises is not None:
            raise raises
        body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        return _Response(body)

    open_.seen = seen  # type: ignore[attr-defined]
    return open_


_OK = {
    "jsonrpc": "2.0",
    "id": 1,
    "result": {
        "isError": False,
        "structuredContent": {"reported_at": "2026-11-30T10:00:00+00:00"},
        "content": [],
    },
}


def _main(
    tmp_path: Path, argv: list[str], sender: Any, *, extra: str = "", clock: float = NOW
) -> int:
    env = _env_file(tmp_path / "cfg", extra=extra)
    return mhr.main(
        argv,
        word="linux",
        env=env,
        state_file=tmp_path / "state" / "s.json",
        clock=lambda: clock,
        reader=lambda word: _reading(),
        env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
        sender=sender,
    )


def _no_token(caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]) -> str:
    out, err = capsys.readouterr()
    text = caplog.text + out + err
    assert TOKEN not in text
    assert "S3cr3tT0k3n" not in text
    return text


class TestTokenRuleThree:
    def _send_with(self, opener: Any) -> Any:
        def sender(url: str, token: str, payload: Any) -> str:
            return mhr.send(url, token, payload, opener=opener)

        return sender

    def test_a_good_run_with_debug(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="machine_health_report")
        assert _main(tmp_path, ["--debug"], self._send_with(_opener(_OK))) == mhr.EXIT_OK
        text = _no_token(caplog, capsys)
        assert "POST https://mcp.metorite.test/mcp" in text
        assert "Metorite stored the report at 2026-11-30T10:00:00+00:00." in text

    @pytest.mark.parametrize(
        "opener,shown",
        [
            (
                _opener(raises=urllib.error.HTTPError(URL, 401, f"Bearer {TOKEN}", {}, None)),  # type: ignore[arg-type]
                "HTTP 401",
            ),
            (_opener(raises=TimeoutError(f"timed out with {TOKEN}")), "TimeoutError"),
            (_opener(raises=urllib.error.URLError(f"no route for {TOKEN}")), "URLError"),
            (
                _opener(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "error": {"code": -32001, "message": f"bad token {TOKEN}"},
                    }
                ),
                "JSON-RPC error -32001",
            ),
            (
                _opener(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "result": {
                            "isError": True,
                            "content": [{"type": "text", "text": f"echo of {TOKEN}"}],
                        },
                    }
                ),
                "[token]",
            ),
            (_opener(b"<html>" + TOKEN.encode() + b"</html>"), "gave no answer"),
            (_opener(b"{" + TOKEN.encode()), "not JSON"),
            (_opener(raises=RuntimeError(f"boom {TOKEN}")), "RuntimeError"),
        ],
    )
    def test_each_failure_path_with_debug(
        self,
        tmp_path: Path,
        opener: Any,
        shown: str,
        caplog: pytest.LogCaptureFixture,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="machine_health_report")
        code = _main(tmp_path, ["--debug"], self._send_with(opener))
        assert code == mhr.EXIT_FAILED
        assert shown in _no_token(caplog, capsys)

    def test_a_bad_env_line_names_the_line_only(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="machine_health_report")
        code = _main(
            tmp_path, ["--debug"], self._send_with(_opener(_OK)), extra=f"Bearer {TOKEN}\n"
        )
        assert code == mhr.EXIT_REFUSED
        assert "Line 6 of the env file is not KEY=VALUE." in _no_token(caplog, capsys)

    def test_an_http_url_to_another_host_is_refused(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="machine_health_report")
        env = _env_file(tmp_path / "cfg")
        env.write_text(
            env.read_text(encoding="utf-8").replace(URL, "http://evil.test/mcp"), encoding="utf-8"
        )
        sent: list[Any] = []
        code = mhr.main(
            ["--debug"],
            word="linux",
            env=env,
            state_file=tmp_path / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=lambda *a: sent.append(a) or "",
        )
        assert code == mhr.EXIT_REFUSED and sent == []
        assert "https" in _no_token(caplog, capsys)
        assert mhr.check_url("http://localhost:8787/mcp")
        assert mhr.check_url("http://127.0.0.1/mcp")


# ── Token rule 4: the transport ─────────────────────────────────────────────


class TestTokenRuleFour:
    def test_one_tools_call_with_a_bearer_and_a_timeout(self) -> None:
        opener = _opener(_OK)
        payload = _payload()
        assert mhr.send(URL, TOKEN, payload, opener=opener) == "2026-11-30T10:00:00+00:00"
        ((request, timeout),) = opener.seen
        assert timeout == mhr.HTTP_TIMEOUT_S == 10
        assert request.full_url == URL and request.get_method() == "POST"
        body = json.loads(request.data)
        assert body["method"] == "tools/call" and body["jsonrpc"] == "2.0"
        assert body["params"]["name"] == "report_box_health"
        assert body["params"]["arguments"] == {k: v for k, v in payload.items() if v is not None}
        # The bearer never follows a redirect, and the body never holds it.
        assert request.unredirected_hdrs["Authorization"] == f"Bearer {TOKEN}"
        assert "Authorization" not in request.headers
        assert TOKEN not in request.data.decode()
        assert request.headers["Mcp-protocol-version"] == mhr.MCP_PROTOCOL_VERSION

    def test_a_redirect_is_refused(self) -> None:
        handler = mhr._NoRedirect()
        request = urllib.request.Request(URL, data=b"{}", method="POST")
        assert (
            handler.redirect_request(request, None, 307, "x", {}, "https://elsewhere.test/") is None
        )

    def test_an_event_stream_answer(self) -> None:
        stream = b"event: message\ndata: " + json.dumps(_OK).encode() + b"\n\n"
        assert mhr.send(URL, TOKEN, _payload(), opener=_opener(stream))

    def test_at_most_one_try_a_minute(self, tmp_path: Path) -> None:
        """A try in this minute of the clock blocks a second try, also after a
        failure. The next minute sends again."""
        calls: list[float] = []

        def failing(url: str, token: str, payload: Any) -> str:
            calls.append(1)
            raise mhr.SendFailed("down")

        minute = (NOW // 60) * 60
        assert _main(tmp_path, [], failing, clock=minute + 5) == mhr.EXIT_FAILED
        assert _main(tmp_path, [], failing, clock=minute + 50) == mhr.EXIT_OK
        assert len(calls) == 1
        assert _main(tmp_path, [], failing, clock=minute + 65) == mhr.EXIT_FAILED
        assert len(calls) == 2
        state = json.loads((tmp_path / "state" / "s.json").read_text(encoding="utf-8"))
        assert state["last_try"] == minute + 65
        assert TOKEN not in json.dumps(state)

    def test_the_dry_run_needs_no_token_and_sends_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        sent: list[Any] = []
        code = mhr.run(
            dry_run=True,
            word="linux",
            env=tmp_path / "none.env",
            state_file=tmp_path / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            sender=lambda *a: sent.append(a) or "",
        )
        assert code == mhr.EXIT_OK and sent == []
        printed = json.loads(capsys.readouterr().out)
        assert printed["os"] == "linux" and printed["sessions"] == 2
        assert not (tmp_path / "s.json").exists()


# ── The error text itself holds no token (fix round, item 7) ───────────────


class TestTheErrorText:
    @pytest.mark.parametrize(
        "raises,text",
        [
            (
                urllib.error.URLError(f"no route {TOKEN}"),
                "The call did not reach Metorite (URLError).",
            ),
            (OSError(f"socket {TOKEN}"), "The call did not reach Metorite (OSError)."),
            (TimeoutError(f"timed out {TOKEN}"), "The call did not reach Metorite (TimeoutError)."),
            (
                ConnectionResetError(f"reset {TOKEN}"),
                "The call did not reach Metorite (ConnectionResetError).",
            ),
            (
                urllib.error.HTTPError(URL, 401, f"Bearer {TOKEN}", {}, None),  # type: ignore[arg-type]
                "Metorite answered HTTP 401.",
            ),
        ],
    )
    def test_each_transport_failure(self, raises: BaseException, text: str) -> None:
        with pytest.raises(mhr.SendFailed) as failed:
            mhr.send(URL, TOKEN, _payload(), opener=_opener(raises=raises))
        assert str(failed.value) == text
        assert TOKEN not in str(failed.value) and "S3cr3t" not in str(failed.value)

    def test_an_answer_that_echoes_the_token(self) -> None:
        echo = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "isError": True,
                "content": [{"type": "text", "text": f"bad token {TOKEN}"}],
            },
        }
        with pytest.raises(mhr.SendFailed) as failed:
            mhr.send(URL, TOKEN, _payload(), opener=_opener(echo))
        assert str(failed.value) == "Metorite refused the report: bad token [token]"
        # Fix round 2: a token that crosses the cut at 200 characters. The
        # text is redacted first and cut after, so no piece of it is left.
        for start in range(185, 201):
            straddle = {
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": "x" * start + TOKEN + " tail"}],
                },
            }
            with pytest.raises(mhr.SendFailed) as failed:
                mhr.send(URL, TOKEN, _payload(), opener=_opener(straddle))
            text = str(failed.value)
            pieces = [TOKEN[i : i + 6] for i in range(len(TOKEN) - 5)]
            assert [p for p in pieces if p in text] == [], (start, text[-40:])
        rpc = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32001, "message": TOKEN}}
        with pytest.raises(mhr.SendFailed) as failed:
            mhr.send(URL, TOKEN, _payload(), opener=_opener(rpc))
        assert str(failed.value) == "Metorite refused the call (JSON-RPC error -32001)."


# ── The opener: no redirect, TLS checks, no proxy for a local URL (items 4, 8)


class _Server(http.server.ThreadingHTTPServer):
    seen: list[tuple[str, str | None]]


class _Handler(http.server.BaseHTTPRequestHandler):
    """A local MCP stand-in. ``/redirect`` answers 307 to ``/other``."""

    server: _Server

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        if self.path == "/redirect":
            self.send_response(307)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/other")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps(_OK).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        return None


@pytest.fixture
def local_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Server]:
    """A server on 127.0.0.1, and a dead proxy in the environment. A request
    that went through the proxy would fail."""
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    server = _Server(("127.0.0.1", 0), _Handler)
    server.seen = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


class TestTheOpener:
    def test_a_local_url_uses_no_proxy(self, local_server: _Server) -> None:
        """``http_proxy`` points at a dead port, yet the call lands: the
        bearer never went to a proxy in clear text."""
        url = f"http://127.0.0.1:{local_server.server_port}/mcp"
        assert mhr.send(url, TOKEN, _payload()) == "2026-11-30T10:00:00+00:00"
        assert local_server.seen == [("/mcp", f"Bearer {TOKEN}")]

    def test_the_real_opener_refuses_a_redirect(self, local_server: _Server) -> None:
        url = f"http://127.0.0.1:{local_server.server_port}/redirect"
        with pytest.raises(mhr.SendFailed) as failed:
            mhr.send(url, TOKEN, _payload())
        assert str(failed.value) == "Metorite answered HTTP 307."
        assert [path for path, _ in local_server.seen] == ["/redirect"]

    def test_tls_checks_stay_on_and_each_redirect_handler_refuses(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("https_proxy", "http://proxy.example:3128")
        for url in (URL, "http://localhost:8787/mcp"):
            opener = mhr.build_opener(url)
            redirects = [
                h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)
            ]
            assert redirects and all(isinstance(h, mhr._NoRedirect) for h in redirects)
            (https,) = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPSHandler)]
            context = https._context  # type: ignore[attr-defined]
            assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        # A local URL: ``ProxyHandler({})`` replaces the proxy of the
        # system, and with no proxy it adds no handler at all.
        for local_url in ("http://[::1]:8787/mcp", "http://127.0.0.1/mcp", "http://localhost/x"):
            handlers = mhr.build_opener(local_url).handlers
            assert not [h for h in handlers if isinstance(h, urllib.request.ProxyHandler)]
        (remote,) = [
            h for h in mhr.build_opener(URL).handlers if isinstance(h, urllib.request.ProxyHandler)
        ]
        # An https call keeps the proxy of the system: the proxy sees a TLS tunnel only.
        assert remote.proxies.get("https") == "http://proxy.example:3128"  # type: ignore[attr-defined]
        text = _SCRIPT.read_text(encoding="utf-8")
        assert "CERT_NONE" not in text and "_create_unverified_context" not in text
        assert "check_hostname = False" not in text


# ── The env file encoding (item 3) ──────────────────────────────────────────


class TestTheEnvEncoding:
    def test_a_utf8_bom_of_powershell_reads(self, tmp_path: Path) -> None:
        path = _env_file(tmp_path)
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        env = mhr.read_env(path, "linux", mode=0o600)
        assert env == {
            "METORITE_MCP_URL": URL,
            "METORITE_BOX_TOKEN": TOKEN,
            "MACHINE_LABEL": "VJ PC",
        }

    @pytest.mark.parametrize(
        "encode",
        [
            lambda text: text.encode("utf-16"),  # with a BOM, as Set-Content -Encoding Unicode
            lambda text: b"\xff\xfe" + text.encode("utf-16-le"),
            lambda text: b"\xfe\xff" + text.encode("utf-16-be"),
            lambda text: text.replace("VJ PC", "Büro").encode("cp1252"),
        ],
    )
    def test_a_file_that_is_not_utf8_is_refused(
        self,
        tmp_path: Path,
        encode: Any,
        caplog: pytest.LogCaptureFixture,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        path = _env_file(tmp_path)
        path.write_bytes(encode(path.read_text(encoding="utf-8")))
        with pytest.raises(mhr.Refusal) as refused:
            mhr.read_env(path, "linux", mode=0o600)
        assert str(refused.value) == "Save machine-health.env as UTF-8."
        caplog.set_level(logging.INFO, logger="machine_health_report")
        code = mhr.main(
            [],
            word="linux",
            env=path,
            state_file=tmp_path / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            env_reader=lambda p, word: mhr.read_env(p, word, mode=0o600),
            sender=lambda *a: "",
        )
        assert code == mhr.EXIT_REFUSED
        assert "Save machine-health.env as UTF-8." in _no_token(caplog, capsys)


# ── The deadline of the whole run (item 5) ──────────────────────────────────


class TestTheDeadline:
    def _kwargs(self, tmp_path: Path, reader: Any) -> dict[str, Any]:
        return {
            "word": "linux",
            "env": _env_file(tmp_path / "cfg"),
            "state_file": tmp_path / "s.json",
            "clock": lambda: NOW,
            "reader": reader,
            "env_reader": lambda p, word: mhr.read_env(p, word, mode=0o600),
            "sender": lambda *a: "2026-11-30T10:00:00+00:00",
        }

    def test_a_hung_run_ends_at_the_deadline(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="machine_health_report")
        fired = threading.Event()
        codes: list[int] = []

        def exit_fn(code: int) -> None:
            codes.append(code)
            fired.set()

        def hung(word: str) -> Any:
            assert fired.wait(10), "the watchdog never fired"
            return _reading()

        started = time.monotonic()
        mhr.main([], deadline_s=0.3, exit_fn=exit_fn, **self._kwargs(tmp_path, hung))
        assert codes == [mhr.EXIT_FAILED]
        assert time.monotonic() - started < 5
        assert "The run passed its deadline of 0.3 s. The script stops." in caplog.text

    def test_a_run_in_time_cancels_the_watchdog(self, tmp_path: Path) -> None:
        codes: list[int] = []
        code = mhr.main(
            [],
            deadline_s=0.3,
            exit_fn=codes.append,
            **self._kwargs(tmp_path, lambda word: _reading()),
        )
        assert code == mhr.EXIT_OK
        time.sleep(0.6)
        assert codes == []

    def test_the_default_is_45_s_and_the_real_exit(self) -> None:
        params = inspect.signature(mhr.main).parameters
        assert mhr.DEADLINE_S == 45 and params["deadline_s"].default == 45
        assert params["exit_fn"].default is os._exit


# ── The state file and the log file (items 11, 13) ──────────────────────────


class TestTheStateFile:
    def test_a_unique_temp_then_an_atomic_replace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        made: list[str] = []
        real = tempfile.mkstemp

        def spy(*args: Any, **kwargs: Any) -> tuple[int, str]:
            handle, name = real(*args, **kwargs)
            made.append(name)
            return handle, name

        monkeypatch.setattr(mhr.tempfile, "mkstemp", spy)
        path = tmp_path / "state" / "s.json"
        mhr.save_state(path, {"v": 1})
        mhr.save_state(path, {"v": 2})
        assert len(set(made)) == 2
        assert all(Path(name).parent == path.parent for name in made)
        assert json.loads(path.read_text(encoding="utf-8")) == {"v": 2}
        assert [p.name for p in path.parent.iterdir()] == ["s.json"]

    def test_a_failed_replace_leaves_no_temp(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fail(*args: Any) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(mhr.os, "replace", fail)
        path = tmp_path / "s.json"
        with pytest.raises(OSError):
            mhr.save_state(path, {"v": 1})
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX mode bits")
    def test_the_file_is_600_in_a_700_folder(self, tmp_path: Path) -> None:
        path = tmp_path / "new" / "s.json"
        mhr.save_state(path, {"v": 1})
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700

    def test_the_log_file_takes_the_lines_and_never_the_token(self, tmp_path: Path) -> None:
        log = tmp_path / "logs" / "machine-health.log"

        def echo(url: str, token: str, payload: Any) -> str:
            raise mhr.SendFailed(mhr._redact(f"echo {token}"))

        try:
            code = mhr.main(
                ["--debug", "--log-file", str(log)],
                word="linux",
                env=_env_file(tmp_path / "cfg"),
                state_file=tmp_path / "s.json",
                clock=lambda: NOW,
                reader=lambda word: _reading(),
                env_reader=lambda p, word: mhr.read_env(p, word, mode=0o600),
                sender=echo,
            )
        finally:
            mhr._setup_logging(False)  # close the file
        assert code == mhr.EXIT_FAILED
        text = log.read_text(encoding="utf-8")
        assert "machine-health: POST https://mcp.metorite.test/mcp" in text
        assert "echo [token]" in text and TOKEN not in text


# ── The install helpers ─────────────────────────────────────────────────────

_HELPER_FILES = (
    "metorite-machine-health.service",
    "metorite-machine-health.timer",
    "metorite-machine-health.xml",
    "com.metorite.machine-health.plist",
)


class TestTheHelpers:
    def test_the_helpers_are_the_three_kinds(self) -> None:
        assert sorted(p.name for p in _HELPERS.iterdir()) == sorted(_HELPER_FILES)

    @pytest.mark.parametrize("name", _HELPER_FILES)
    def test_no_token_no_token_path_and_no_token_argument(self, name: str) -> None:
        text = (_HELPERS / name).read_text(encoding="utf-8")
        lower = text.lower()
        for word in (
            "metorite_box_token",
            "machine-health.env",
            "environmentfile",
            "--token",
            "bearer",
            "mbt_",
            "authorization",
            "--env",
            "agent_box_health",
        ):
            assert word not in lower, (name, word)

    @pytest.mark.parametrize("name", _HELPER_FILES)
    def test_each_helper_asks_for_the_label(self, name: str) -> None:
        assert "MACHINE_LABEL" in (_HELPERS / name).read_text(encoding="utf-8")

    def test_the_systemd_unit_runs_the_script_each_minute(self) -> None:
        unit = (_HELPERS / "metorite-machine-health.service").read_text(encoding="utf-8")
        timer = (_HELPERS / "metorite-machine-health.timer").read_text(encoding="utf-8")
        assert "ExecStart=/usr/bin/python3 %h/.local/lib/metorite/machine_health_report.py\n" in (
            unit
        )
        assert "Type=oneshot" in unit
        assert "UMask=0077\n" in unit
        assert "OnUnitActiveSec=1min" in timer
        # The env file is made under umask 077, never written and then chmodded.
        assert "(umask 077 && mkdir -p <the folder> && touch <the file>)" in unit
        assert "Never write the file\n#      first and chmod it later" in unit

    def test_the_windows_task(self) -> None:
        """A time trigger each minute (not only at logon), a principal for the
        user who registers it, a visible task, and a log file for pyw.exe."""
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        text = (_HELPERS / "metorite-machine-health.xml").read_text(encoding="utf-8")
        root = ET.fromstring(text.encode("utf-8"))
        triggers = root.find("t:Triggers", ns)
        assert triggers is not None
        assert [t.tag.split("}")[1] for t in triggers] == ["TimeTrigger"]
        assert root.findtext(".//t:TimeTrigger/t:Repetition/t:Interval", namespaces=ns) == "PT1M"
        assert root.findtext(".//t:TimeTrigger/t:Repetition/t:Duration", namespaces=ns) is None
        assert root.findtext(".//t:TimeTrigger/t:Enabled", namespaces=ns) == "true"
        # The UserId rule: the file holds a placeholder, and the register step
        # puts in the domain and the name of the user who runs it.
        assert root.findtext(".//t:Principal/t:UserId", namespaces=ns) == "METORITE_CURRENT_USER"
        assert root.findtext(".//t:Principal/t:LogonType", namespaces=ns) == "InteractiveToken"
        assert root.findtext(".//t:Principal/t:RunLevel", namespaces=ns) == "LeastPrivilege"
        assert (
            ".Replace(\n           'METORITE_CURRENT_USER', \"$env:USERDOMAIN\\$env:USERNAME\")"
            in (text)
        )
        assert root.findtext(".//t:Settings/t:Hidden", namespaces=ns) == "false"
        assert root.findtext(".//t:Settings/t:ExecutionTimeLimit", namespaces=ns) == "PT1M"
        assert root.findtext(".//t:Exec/t:Command", namespaces=ns) == "pyw.exe"
        arguments = root.findtext(".//t:Exec/t:Arguments", namespaces=ns) or ""
        assert arguments == (
            '-3 "%LOCALAPPDATA%\\Metorite\\machine_health_report.py" --log-file'
            ' "%LOCALAPPDATA%\\Metorite\\machine-health.log"'
        )
        # The ACL step, word for word, before the step that writes the env file.
        # It names the same user as the task: the domain and the name.
        acl = (
            'icacls "%APPDATA%\\Metorite" /inheritance:r /grant:r'
            ' "%USERDOMAIN%\\%USERNAME%:(OI)(CI)F"'
        )
        assert acl in text
        assert text.index(acl) < text.index("2. Write the env file")
        # Fix round 2: psutil, and a dry run that checks the three keys.
        assert "set PIP_USER=1\n         py -3 -m pip install psutil" in text
        dry = 'py -3 "%LOCALAPPDATA%\\Metorite\\machine_health_report.py" -n'
        assert dry in text
        assert "The output must hold mem_total_mb, cpu_pct and sessions." in text
        assert text.index("py -3 -m pip install psutil") < text.index(dry)
        assert text.index(dry) < text.index("Register-ScheduledTask -TaskName")

    def test_the_launchd_agent_runs_each_minute(self) -> None:
        with (_HELPERS / "com.metorite.machine-health.plist").open("rb") as fh:
            plist = plistlib.load(fh)
        assert plist["StartInterval"] == 60
        command = plist["ProgramArguments"][-1]
        assert command.startswith("umask 077; exec ")
        # Fix round 3: the script writes its own log, which it cuts at 1 MB.
        # launchd sends stdout and stderr to a crash file only.
        assert command.endswith(
            'machine_health_report.py" --log-file "$HOME/Library/Logs/Metorite/machine-health.log"'
        )
        crash = "METORITE_HOME/Library/Logs/Metorite/machine-health-crash.log"
        assert plist["StandardOutPath"] == crash and plist["StandardErrorPath"] == crash
        assert mhr.LOG_FILE_MAX_BYTES == 1_000_000

    def test_each_macos_step_names_the_python_that_launchd_runs(self) -> None:
        """Fix round 3: launchd runs the interpreter of ProgramArguments. The
        install step, the dry-run step and the WARNING text name the same one.
        A python3 first on PATH (python.org, Homebrew, pyenv, uv) is another
        Python, so psutil would land in the wrong one."""
        text = (_HELPERS / "com.metorite.machine-health.plist").read_text(encoding="utf-8")
        with (_HELPERS / "com.metorite.machine-health.plist").open("rb") as fh:
            plist = plistlib.load(fh)
        match = re.match(r"umask 077; exec (\S+) ", plist["ProgramArguments"][-1])
        assert match is not None
        python = match.group(1)
        assert python == "/usr/bin/python3"
        install = f"PIP_USER=1 {python} -m pip install psutil"
        dry = f'{python} "$HOME/.local/lib/metorite/machine_health_report.py" -n'
        assert install in text and dry in text
        assert mhr.PSUTIL_INSTALL["macos"] == f"{python} -m pip install --user psutil"
        assert "The output must hold mem_total_mb, cpu_pct and sessions." in text
        assert text.index(install) < text.index(dry) < text.index("launchctl load")
        # No step names a bare python3 from PATH.
        (comment,) = re.findall(r"<!--(.*?)-->", text, re.DOTALL)
        assert re.findall(r"(?<!/usr/bin/)\bpython3\b", comment) == []

    @pytest.mark.parametrize(
        "name", ["metorite-machine-health.xml", "com.metorite.machine-health.plist"]
    )
    def test_an_xml_comment_holds_no_double_hyphen(self, name: str) -> None:
        """An XML parser refuses ``--`` inside a comment, and so would Task
        Scheduler and launchd. So the steps use PIP_USER=1 and ``-n``."""
        text = (_HELPERS / name).read_text(encoding="utf-8")
        for comment in re.findall(r"<!--(.*?)-->", text, re.DOTALL):
            assert "--" not in comment, name

    def test_the_reporter_never_names_the_table(self) -> None:
        """The one-channel rule of SW-77a: the reporter reaches the record
        only through ``report_box_health``."""
        assert not re.search(
            r"agent_box_health", _SCRIPT.read_text(encoding="utf-8"), re.IGNORECASE
        )
        for path in _HELPERS.iterdir():
            assert not re.search(
                r"agent_box_health", path.read_text(encoding="utf-8"), re.IGNORECASE
            ), path.name


# ── The limits (LIMIT-1b, agent_coordination.md §3.12.20) ───────────────────

#: The state file of the lane keeper (LIMIT-1a), 5 minutes old.
STATE_AT = "2025-11-30T10:48:20Z"


def _state(*limits: dict[str, Any], updated_at: str = STATE_AT) -> dict[str, Any]:
    return {"version": 1, "updated_at": updated_at, "limits": list(limits)}


def _item(kind: str = "subscription", **over: Any) -> dict[str, Any]:
    item = {
        "kind": kind,
        "since": "2025-11-30T10:00:00Z",
        "resets_at": "2025-11-30T14:00:00Z",
        "account_masked": "a***@example.com",
        "lanes": ["lane-1", "gcp-2"],
    }
    item.update(over)
    return item


class TestTheLimits:
    def test_an_open_limit_goes_and_sets_quota_limited(self) -> None:
        limits = mhr.clean_limits(_state(_item(), _item("api_credits", lanes=[])), NOW)
        assert limits == [_item(), _item("api_credits", lanes=[])]
        payload = mhr.collect(_reading(), {}, now=NOW, label="VJ PC", limits=limits)
        assert payload["limits"] == limits and payload["quota_state"] == "limited"

    def test_no_limit_sends_an_empty_list_and_quota_ok(self) -> None:
        # MCAP-5b: the route sets quota_state from each report, so a fresh
        # file with no open limit must say "ok", not leave the default.
        limits = mhr.clean_limits(_state(), NOW)
        payload = mhr.collect(_reading(), {}, now=NOW, label="VJ PC", limits=limits)
        assert payload["limits"] == [] and payload["quota_state"] == "ok"

    @pytest.mark.parametrize(
        "state",
        [
            None,
            [],
            {"version": 2, "updated_at": STATE_AT, "limits": []},
            {"version": 1, "limits": []},
            {"version": 1, "updated_at": "soon", "limits": []},
            {"version": 1, "updated_at": STATE_AT, "limits": "none"},
            _state(updated_at="2025-11-30T10:20:00Z"),
            _state(updated_at="2025-11-30T11:00:00Z"),
        ],
    )
    def test_an_old_or_damaged_state_adds_no_field(self, state: Any) -> None:
        assert mhr.clean_limits(state, NOW) is None
        payload = mhr.collect(_reading(), {}, now=NOW, label="x", limits=None)
        assert "limits" not in payload and "quota_state" not in payload

    def test_an_item_the_server_would_refuse_drops_out(self) -> None:
        limits = mhr.clean_limits(
            _state(
                _item("weekly"),
                _item(since="yesterday"),
                _item(),
                _item(since="2025-11-30T10:30:00Z"),
                "not an item",
                _item("api_credits"),
                _item("api_credits"),
            ),
            NOW,
        )
        assert limits == [_item(), _item("api_credits")]

    def test_a_bad_optional_value_goes_as_null_and_a_bad_lane_drops(self) -> None:
        (item,) = mhr.clean_limits(
            _state(
                _item(
                    resets_at="later",
                    account_masked="alice@example.com",
                    lanes=[
                        "lane-1",
                        "",
                        "x" * 41,
                        "lane\u202e2",
                        7,
                        "lane-1",
                        "bob@example.com",
                        "gcp-2",
                    ],
                )
            ),
            NOW,
        )
        assert item["resets_at"] is None and item["account_masked"] is None
        assert item["lanes"] == ["lane-1", "gcp-2"]
        many = mhr.clean_limits(_state(_item(lanes=[f"l{i}" for i in range(40)])), NOW)
        assert len(many[0]["lanes"]) == mhr.LIMIT_LANES_MAX

    def test_what_leaves_holds_no_raw_address_token_or_error_text(self) -> None:
        hostile = _item(
            account_masked="alice@example.com",
            error="Your credit balance is too low. Token mbt_leak",
            account="alice@example.com",
            transcript="/home/alice/.claude/projects/x.jsonl",
        )
        limits = mhr.clean_limits(_state(hostile), NOW)
        text = json.dumps(mhr.collect(_reading(), {}, now=NOW, label="x", limits=limits))
        for leak in ("alice", "mbt_", "balance", "/home", "jsonl"):
            assert leak not in text, leak
        assert set(limits[0]) == {"kind", "since", "resets_at", "account_masked", "lanes"}

    def test_the_payload_with_limits_passes_the_edge_and_the_route(self) -> None:
        pytest.importorskip("gateway.routes.box_health")
        from agent_edge import tools
        from gateway.routes import box_health

        limits = mhr.clean_limits(_state(_item(), _item("api_credits", resets_at=None)), NOW)
        payload = mhr.collect(_reading(), {}, now=NOW, label="VJ PC", limits=limits)
        arguments = mhr.rpc_body(payload)["params"]["arguments"]
        args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, arguments)
        assert tools.box_limits_ok(args["limits"])
        body = box_health.BoxHealthIn.model_validate(arguments)
        assert body.quota_state == "limited" and body.limits is not None

    def test_the_state_file_is_read_from_its_place(self, tmp_path: Path) -> None:
        path = tmp_path / "limit-state.json"
        assert mhr.read_limits(path, NOW) is None
        path.write_text("{not json", encoding="utf-8")
        assert mhr.read_limits(path, NOW) is None
        path.write_text(json.dumps(_state(_item())), encoding="utf-8")
        assert mhr.read_limits(path, NOW) == [_item()]
        assert mhr.limit_state_path({}, {"HOME": "/h"}) == Path("/h/lanes/limit-state.json")
        assert mhr.limit_state_path({}, {mhr.LIMIT_STATE_ENV: "/x/s.json"}) == Path("/x/s.json")
        assert mhr.limit_state_path(
            {mhr.LIMIT_STATE_ENV: "/e/s.json"}, {mhr.LIMIT_STATE_ENV: "/x/s.json"}
        ) == Path("/e/s.json")

    def test_a_time_at_the_calendar_edge_drops_its_item(self) -> None:
        """Review P2 c. A time that the calendar takes and UTC does not never
        stops the reporter. Its ``since`` drops the item, its ``resets_at``
        goes as null, and its ``updated_at`` drops the whole file."""
        edge, high = "0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"
        limits = mhr.clean_limits(
            _state(_item(since=edge), _item("api_credits", resets_at=edge)), NOW
        )
        assert limits == [_item("api_credits", resets_at=None)]
        assert mhr.clean_limits(_state(_item(), updated_at=edge), NOW) is None
        assert mhr.clean_limits(_state(_item(), updated_at=high), NOW) is None

    @pytest.mark.parametrize(
        "body",
        [
            json.dumps(_state(_item(), updated_at="0001-01-01T00:00:00+01:00")),
            "[" * 200_000 + "]" * 200_000,
            '{"a":' * 200_000 + "1" + "}" * 200_000,
        ],
    )
    def test_a_bad_state_file_still_sends_the_report(self, tmp_path: Path, body: str) -> None:
        """Review P2 c. A state file that nests too deep for the parser, or
        holds a time at the calendar edge, gives no ``limits``. The report
        still goes."""
        state = tmp_path / "limit-state.json"
        state.write_text(body, encoding="utf-8")
        assert mhr.read_limits(state, NOW) is None
        sent: list[Any] = []
        env = _env_file(tmp_path / "cfg", extra=f"{mhr.LIMIT_STATE_ENV}={state}\n")
        code = mhr.run(
            word="linux",
            env=env,
            state_file=tmp_path / "state" / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=lambda url, token, payload: sent.append(payload) or "now",
            host_reader=lambda: "aroh-dev-1",
        )
        assert code == mhr.EXIT_OK
        (payload,) = sent
        assert "limits" not in payload and "quota_state" not in payload

    def test_a_run_sends_the_limits_and_the_declared_host(self, tmp_path: Path) -> None:
        state = tmp_path / "limit-state.json"
        state.write_text(json.dumps(_state(_item())), encoding="utf-8")
        sent: list[Any] = []
        env = _env_file(tmp_path / "cfg", extra=f"{mhr.LIMIT_STATE_ENV}={state}\n")
        code = mhr.run(
            word="linux",
            env=env,
            state_file=tmp_path / "state" / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=lambda url, token, payload: sent.append(payload) or "now",
            host_reader=lambda: "aroh-dev-1",
        )
        assert code == mhr.EXIT_OK
        (payload,) = sent
        assert payload["limits"] == [_item()] and payload["quota_state"] == "limited"
        # MACHINE_LABEL of the env file comes before the declared host.
        assert payload["host_label"] == "VJ PC"


#: FLEET-3 (task 5083). A signed_out item of the lane keeper.
def _signed_out(*sign_in: str) -> dict[str, Any]:
    return _item(
        "signed_out", resets_at=None, sign_in=list(sign_in or ("claude",)), lanes=["lane-1"]
    )


class TestTheSignedOutKind:
    """FLEET-3 (task 5083, D252): the third kind, ``signed_out``."""

    def test_the_copies_of_the_sign_in_words(self) -> None:
        from acb_auth import agent_oauth

        assert mhr.LIMIT_SIGNED_OUT == agent_oauth.BOX_LIMIT_SIGNED_OUT
        assert mhr.LIMIT_SIGN_INS == agent_oauth.BOX_LIMIT_SIGN_INS

    def test_a_signed_out_item_keeps_its_sign_in_and_no_quota(self) -> None:
        limits = mhr.clean_limits(_state(_signed_out("metorite", "claude", "x", "claude")), NOW)
        assert limits == [_signed_out("claude", "metorite")]
        payload = mhr.collect(_reading(), {}, now=NOW, label="VJ PC", limits=limits)
        # D4: no quota_state, and the Claude sign-in reads signed_out.
        assert "quota_state" not in payload and payload["sign_in_state"] == "signed_out"
        only_mcp = mhr.clean_limits(_state(_signed_out("metorite")), NOW)
        payload = mhr.collect(_reading(), {}, now=NOW, label="x", limits=only_mcp)
        assert "quota_state" not in payload and "sign_in_state" not in payload
        # With a usage limit too, quota_state is limited.
        both = mhr.clean_limits(_state(_item(), _signed_out()), NOW)
        payload = mhr.collect(_reading(), {}, now=NOW, label="x", limits=both)
        assert payload["quota_state"] == "limited"

    def test_only_signed_out_holds_sign_in_and_three_kinds_fit(self) -> None:
        limits = mhr.clean_limits(
            _state(
                _item(sign_in=["claude"]),
                _item("api_credits"),
                _signed_out(),
                _signed_out("metorite"),
            ),
            NOW,
        )
        assert [i["kind"] for i in limits] == ["subscription", "api_credits", "signed_out"]
        assert "sign_in" not in limits[0] and limits[2]["sign_in"] == ["claude"]
        # A signed_out item with no good word goes with no key.
        (bare,) = mhr.clean_limits(_state(_item("signed_out", sign_in=["github"])), NOW)
        assert "sign_in" not in bare

    def test_the_payload_passes_the_edge_and_the_route(self) -> None:
        pytest.importorskip("gateway.routes.box_health", reason="gateway not installed")
        from agent_edge import tools
        from gateway.routes import box_health

        limits = mhr.clean_limits(
            _state(_item(), _item("api_credits"), _signed_out("claude", "metorite")), NOW
        )
        payload = mhr.collect(_reading(), {}, now=NOW, label="VJ PC", limits=limits)
        args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, dict(payload))
        assert tools.box_limits_ok(args["limits"])
        body = box_health.BoxHealthIn.model_validate(args)
        assert body.sign_in_state == "signed_out" and body.limits is not None
        assert body.limits[2].sign_in == ["claude", "metorite"]

    def test_an_old_reporter_with_a_new_keeper_sends_no_signed_out(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Acceptance 7. The reporter of LIMIT-1b knew two kinds and two
        items. It drops the third kind, so its report never gets a 422."""
        monkeypatch.setattr(mhr, "LIMIT_KINDS", ("subscription", "api_credits"))
        monkeypatch.setattr(mhr, "LIMITS_MAX", 2)
        state = _state(_item(), _item("api_credits"), _signed_out())
        limits = mhr.clean_limits(state, NOW)
        assert [i["kind"] for i in limits] == ["subscription", "api_credits"]
        only = mhr.clean_limits(_state(_signed_out()), NOW)
        assert only == []

    def _run(self, tmp_path: Path, sender: Any, *items: dict[str, Any]) -> int:
        tmp_path.mkdir(parents=True, exist_ok=True)
        state = tmp_path / "limit-state.json"
        state.write_text(json.dumps(_state(*items)), encoding="utf-8")
        env = _env_file(tmp_path / "cfg", extra=f"{mhr.LIMIT_STATE_ENV}={state}\n")
        return mhr.main(
            [],
            word="linux",
            env=env,
            state_file=tmp_path / "state" / "s.json",
            clock=lambda: NOW,
            reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=sender,
            host_reader=lambda: "aroh-dev-1",
        )

    def test_an_old_server_refuses_signed_out_and_the_reporter_tries_once_more(
        self, tmp_path: Path
    ) -> None:
        """D9. A refusal of a report with a signed_out item sends ONE more
        report, with no signed_out item. The second one lands."""
        sent: list[dict[str, Any]] = []

        def old_server(url: str, token: str, payload: dict[str, Any]) -> str:
            sent.append(payload)
            if any(i["kind"] == "signed_out" for i in payload.get("limits") or ()):
                raise mhr.ReportRefused("Metorite refused the report: a value")
            return "now"

        code = self._run(tmp_path, old_server, _item(), _signed_out())
        assert code == mhr.EXIT_OK
        assert [[i["kind"] for i in p["limits"]] for p in sent] == [
            ["subscription", "signed_out"],
            ["subscription"],
        ]
        assert sent[1]["quota_state"] == "limited"

    def test_a_second_refusal_fails_and_no_third_try_goes(self, tmp_path: Path) -> None:
        sent: list[dict[str, Any]] = []

        def refuse(url: str, token: str, payload: dict[str, Any]) -> str:
            sent.append(payload)
            raise mhr.ReportRefused("Metorite refused the report: a value")

        assert self._run(tmp_path, refuse, _signed_out()) == mhr.EXIT_FAILED
        assert [p["limits"] for p in sent] == [[_signed_out()], []]

    def test_a_refusal_with_no_signed_out_and_a_transport_failure_send_once(
        self, tmp_path: Path
    ) -> None:
        sent: list[dict[str, Any]] = []

        def refuse(url: str, token: str, payload: dict[str, Any]) -> str:
            sent.append(payload)
            raise mhr.ReportRefused("Metorite refused the report: a value")

        assert self._run(tmp_path, refuse, _item()) == mhr.EXIT_FAILED
        assert len(sent) == 1

        def down(url: str, token: str, payload: dict[str, Any]) -> str:
            sent.append(payload)
            raise mhr.SendFailed("Metorite answered HTTP 502.")

        assert self._run(tmp_path / "b", down, _signed_out()) == mhr.EXIT_FAILED
        assert len(sent) == 2

    def test_send_names_a_refusal(self) -> None:
        refused = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {
                "isError": True,
                "content": [{"type": "text", "text": "The input 'limits' holds a value."}],
            },
        }
        with pytest.raises(mhr.ReportRefused):
            mhr.send(URL, TOKEN, _payload(), opener=_opener(refused))
        bad_params = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "x"}}
        with pytest.raises(mhr.ReportRefused):
            mhr.send(URL, TOKEN, _payload(), opener=_opener(bad_params))
        other = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32001, "message": "x"}}
        with pytest.raises(mhr.SendFailed) as failed:
            mhr.send(URL, TOKEN, _payload(), opener=_opener(other))
        assert not isinstance(failed.value, mhr.ReportRefused)


class TestTheDeclaredHost:
    """LIMIT-1b (§3.12.20 rule 5): the label is ``MACHINE_LABEL``, else the
    ``METORITE_HOST`` that a session notice sends, else the MCAP-1 fallback."""

    def test_the_order(self) -> None:
        assert mhr.choose_label("VJ PC", "box", "linux", declared="aroh-dev-1") == "VJ PC"
        assert mhr.choose_label(None, "box", "linux", declared="aroh-dev-1") == "aroh-dev-1"
        assert mhr.choose_label(None, "box", "linux", declared=None) == "box"
        assert mhr.choose_label(None, "a@b", "linux", declared="VJ\u202ePC") == "linux"

    def test_the_file_reads_as_the_session_notice_reads_it(self) -> None:
        text = (
            "# my box\n"
            'export METORITE_HOST="aroh-dev-1"  # a VPS\n'
            "METORITE_HOST_KIND=server\n"
            "BAD LINE\n"
        )
        assert mhr.machine_host(text, {}) == "aroh-dev-1"
        assert mhr.machine_host("METORITE_HOST=a\nMETORITE_HOST=b\n", {}) == "b"
        assert mhr.machine_host(text, {"METORITE_HOST": "Ingenuity"}) == "Ingenuity"
        assert mhr.machine_host("METORITE_HOST=box\x07one\n", {}) == "boxone"
        assert mhr.machine_host("METORITE_HOST=" + "x" * 70, {}) == "x" * 60
        assert mhr.machine_host("", {}) is None
        assert mhr.machine_host("METORITE_HOST=\n", {}) is None

    def test_the_file_of_the_home_folder(self, tmp_path: Path) -> None:
        folder = tmp_path / ".config" / "metorite"
        folder.mkdir(parents=True)
        (folder / "machine.env").write_text("METORITE_HOST=metorite-home\n", encoding="utf-8")
        assert _READ_MACHINE_HOST({"HOME": str(tmp_path)}) == "metorite-home"
        assert _READ_MACHINE_HOST({"HOME": str(tmp_path / "none")}) is None


def _idle_line(stamp: str, state: str, leaf: str = "would", target: str = "/t") -> str:
    return f"{stamp}\tmetorite-home\t{state}\t{leaf}\t{target}\tmt-0000\treason"


def _stamp(ago_s: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago_s))


class TestTheIdleCounts:
    """MCAP-5b (task 5123): the one report carries the idle counts."""

    def test_the_keys_are_the_keys_of_agent_oauth(self) -> None:
        from acb_auth import agent_oauth

        assert tuple(mhr.IDLE_KEYS) == agent_oauth.BOX_IDLE_KEYS

    def test_no_file_adds_no_idle_counts_and_no_error(self, tmp_path: Path) -> None:
        assert mhr.read_idle_counts(tmp_path / "none.tsv", NOW) is None
        assert "idle_counts" not in mhr.collect(_reading(), {}, now=NOW, label="VJ PC")

    def test_the_newest_run_counts_and_a_stale_run_does_not(self, tmp_path: Path) -> None:
        now = time.time()
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60))
        old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 4000))
        path = tmp_path / "idle.tsv"
        path.write_text("\n".join([
            _idle_line(old, "S1"),
            _idle_line(stamp, "S2"), _idle_line(stamp, "S2", "did"),
            _idle_line(stamp, "RESCUE"), _idle_line(stamp, "S3", target="-"),
        ]) + "\n", encoding="utf-8")
        counts = mhr.read_idle_counts(path, now)
        assert counts["S2"] == {"did": 1, "would": 1}
        assert counts["S1"] == {"did": 0, "would": 0} and counts["S3"] == {"did": 0, "would": 0}
        assert sorted(counts) == sorted(mhr.IDLE_KEYS)
        assert mhr.read_idle_counts(path, now + 20000) is None

    def test_the_counts_equal_those_of_box_health_sh(self, tmp_path: Path) -> None:
        """One rule, two copies: box_health.sh sends only without
        machine-health.env, and the counts must equal."""
        import subprocess

        now = time.time()
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 30))
        path = tmp_path / "idle.tsv"
        path.write_text("\n".join(
            [_idle_line(stamp, s, leaf) for s in ("S1", "S4", "S4", "UNKNOWN", "REAPER")
             for leaf in ("would", "did")] + [_idle_line(stamp, "S5", target="-")]) + "\n",
            encoding="utf-8")
        sh = (_REPO / "scripts" / "home_server" / "box_health.sh").read_text(encoding="utf-8")
        body = re.search(r"python3 - \"\$IDLE_REPORT\" \"\$BOX_IDLE_KEYS\" \"\$@\" <<'PY'\n(.*?)\nPY\n",
                         sh, re.S)
        assert body, "box_health.sh record_body moved"
        out = subprocess.run(
            [sys.executable, "-c", body.group(1), str(path), " ".join(mhr.IDLE_KEYS),
             "100", "0.5", "2", "ok"],
            capture_output=True, text=True, check=True, timeout=30).stdout
        theirs = json.loads(out)["params"]["arguments"]["idle_counts"]
        assert theirs == mhr.read_idle_counts(path, now)

    def test_a_run_sends_idle_counts_with_the_capacity(self, tmp_path: Path) -> None:
        stamp = _stamp(60)
        idle = tmp_path / "idle.tsv"
        idle.write_text(_idle_line(stamp, "S2") + "\n", encoding="utf-8")
        sent: list[Any] = []
        env = _env_file(tmp_path / "cfg", extra=f"{mhr.IDLE_REPORT_ENV}={idle}\n")
        code = mhr.run(
            word="linux", env=env, state_file=tmp_path / "state" / "s.json",
            clock=time.time, reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=lambda url, token, payload: sent.append(payload) or "now",
            host_reader=lambda: None,
        )
        assert code == mhr.EXIT_OK
        (payload,) = sent
        assert payload["idle_counts"]["S2"] == {"did": 0, "would": 1}
        assert payload["mem_free_mb"] is not None

    def test_a_bad_idle_file_never_loses_the_report(self, tmp_path: Path, monkeypatch) -> None:
        def boom(path: Path, now: float) -> Any:
            raise ValueError("bad tsv")

        monkeypatch.setattr(mhr, "read_idle_counts", boom)
        sent: list[Any] = []
        env = _env_file(tmp_path / "cfg")
        code = mhr.run(
            word="linux", env=env, state_file=tmp_path / "state" / "s.json",
            clock=time.time, reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=lambda url, token, payload: sent.append(payload) or "now",
            host_reader=lambda: None,
        )
        assert code == mhr.EXIT_OK
        (payload,) = sent
        assert "idle_counts" not in payload and payload["mem_free_mb"] is not None


class TestTheSentStamp:
    """MCAP-5b: box_health.sh skips only while this stamp is fresh."""

    def _run(self, tmp_path: Path, sender: Any) -> None:
        env = _env_file(tmp_path / "cfg")
        mhr.run(
            word="linux", env=env, state_file=tmp_path / "state" / "s.json",
            clock=time.time, reader=lambda word: _reading(),
            env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
            sender=sender, host_reader=lambda: None,
        )

    def test_an_accepted_send_writes_the_stamp_and_no_token(self, tmp_path: Path) -> None:
        self._run(tmp_path, lambda url, token, payload: "now")
        text = (tmp_path / "state" / "machine-health.sent").read_text(encoding="utf-8")
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\n", text)
        assert TOKEN not in text

    def test_a_failed_send_writes_no_stamp(self, tmp_path: Path) -> None:
        def fail(url: str, token: str, payload: Any) -> str:
            raise mhr.SendFailed("Metorite answered HTTP 500.")

        with pytest.raises(mhr.SendFailed):
            self._run(tmp_path, fail)
        assert not (tmp_path / "state" / "machine-health.sent").exists()


def test_the_reporter_avoids_datetime_utc_for_old_python():
    """MCAP-5b review P2: ``datetime.UTC`` needs Python 3.11, and macOS runs 3.9."""
    src = (Path(__file__).resolve().parents[2] / "scripts" / "machine_health_report.py").read_text(encoding="utf-8")
    assert "datetime.UTC" not in src


def test_fleet_3_only_a_payload_refusal_is_retried() -> None:
    """A busy answer must not send a report without ``signed_out``, because the
    server would read that as a recovery. The texts are the ones of the edge."""
    from agent_edge import tools

    def answer(text: str):
        body = {
            "jsonrpc": "2.0",
            "id": 1,
            "result": {"isError": True, "content": [{"type": "text", "text": text}]},
        }
        return lambda _request, _timeout: io.BytesIO(json.dumps(body).encode())

    for text, kind in (
        (tools.TEXT_BOX_HEALTH_REFUSED, mhr.ReportRefused),
        (tools.TEXT_BOX_LIMITS_REFUSED, mhr.ReportRefused),
        (tools.TEXT_BUSY, mhr.SendFailed),
        (tools.TEXT_CAP, mhr.SendFailed),
        (tools.TEXT_BOX_ONLY, mhr.SendFailed),
    ):
        with pytest.raises(mhr.SendFailed) as failed:
            mhr.send("https://example.test/mcp", "t" * 32, {}, opener=answer(text))
        assert type(failed.value) is kind, text


# ── FLEET-8 (task 5089): the accounts of hub status --json ──────────────────


def _hub(ident: str, **over: Any) -> dict[str, Any]:
    return {"id": ident, "provider": "claude", "plan": "Pro", "live": False, "saved": True,
            "email": "alice@example.com", "session": {"pct": 10, "resetsAt": None},
            "weekly": None, "usageError": None, **over}


class TestTheAccounts:
    """FLEET-8. The map lives in :func:`mhr.clean_accounts`.
    ``test_box_health_send.py`` holds it equal to the copy of box_health.sh,
    with each case of the map."""

    def test_a_hub_answer_becomes_the_wire_items(self) -> None:
        out = mhr.clean_accounts({"accounts": [
            _hub("0123456789ab", live=True), _hub("ba9876543210", live=True,
                                                  usageError="Token expired")]})
        assert out == [
            {"id": "0123456789ab", "provider": "claude", "plan": "Pro", "live": True,
             "session_pct": 10, "session_resets_at": None, "weekly_pct": None,
             "weekly_resets_at": None, "usage_error": None},
            {"id": "ba9876543210", "provider": "claude", "plan": "Pro", "live": False,
             "session_pct": 10, "session_resets_at": None, "weekly_pct": None,
             "weekly_resets_at": None, "usage_error": "token_expired"}]
        assert "alice" not in json.dumps(out)
        assert mhr.clean_accounts({"accounts": "x"}) is None and mhr.clean_accounts([]) is None
        # FLEET-8 review: a listed account in a format the reporter does not
        # know gives no field, never an empty list that reads "no account".
        assert mhr.clean_accounts({"accounts": [
            {"id": "a1b2c3d4e5f6a7b8", "provider": "claude", "live": True}]}) is None
        assert mhr.clean_accounts({"accounts": []}) == []

    def test_the_hub_is_read_with_a_timeout_and_never_logged(self) -> None:
        calls: list[tuple[Any, ...]] = []

        def run(argv: list[str], **kw: Any) -> Any:
            calls.append((argv, kw["timeout"]))
            return SimpleNamespace(returncode=0, stdout=json.dumps(
                {"accounts": [_hub("0123456789ab")]}).encode())

        out = mhr.read_hub_accounts(which=lambda name: "/opt/hub", run=run)
        assert [a["id"] for a in out or []] == ["0123456789ab"]
        assert calls == [(["/opt/hub", "status", "--json"], mhr.HUB_TIMEOUT_S)]
        assert mhr.read_hub_accounts(which=lambda name: None, run=run) is None

        def fails(argv: list[str], **kw: Any) -> Any:
            return SimpleNamespace(returncode=1, stdout=b"{}")

        def hangs(argv: list[str], **kw: Any) -> Any:
            import subprocess
            raise subprocess.TimeoutExpired(argv, kw["timeout"])

        for runner in (fails, hangs, lambda argv, **kw: SimpleNamespace(
                returncode=0, stdout=b"not json")):
            assert mhr.read_hub_accounts(which=lambda name: "/opt/hub", run=runner) is None

    def test_the_report_carries_the_accounts(self, tmp_path: Path) -> None:
        sent: list[dict[str, Any]] = []
        env = _env_file(tmp_path / "cfg")
        mhr.run(word="linux", env=env, state_file=tmp_path / "state" / "s.json",
                clock=time.time, reader=lambda word: _reading(),
                env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
                sender=lambda url, token, payload: sent.append(payload) or "now",
                host_reader=lambda: None,
                hub_reader=lambda: mhr.clean_accounts({"accounts": [_hub("0123456789ab")]}))
        assert [a["id"] for a in sent[0]["accounts"]] == ["0123456789ab"]

    def test_an_old_server_refuses_accounts_and_the_reporter_tries_once_more(
        self, tmp_path: Path
    ) -> None:
        """A server from before FLEET-8 refuses ``accounts``. ONE more report
        goes, with no ``accounts``, and it lands."""
        sent: list[dict[str, Any]] = []

        def old_server(url: str, token: str, payload: dict[str, Any]) -> str:
            sent.append(payload)
            if "accounts" in payload:
                raise mhr.ReportRefused("Metorite refused the report: a value")
            return "now"

        env = _env_file(tmp_path / "cfg")
        code = mhr.main([], word="linux", env=env, state_file=tmp_path / "state" / "s.json",
                        clock=lambda: NOW, reader=lambda word: _reading(),
                        env_reader=lambda path, word: mhr.read_env(path, word, mode=0o600),
                        sender=old_server, host_reader=lambda: None,
                        hub_reader=lambda: [])
        assert code == mhr.EXIT_OK
        assert ["accounts" in p for p in sent] == [True, False]
        assert mhr.without_new_keys({"sessions": 1}) is None
