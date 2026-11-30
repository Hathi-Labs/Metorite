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
* **The label** (rule B6, ``TestTheLabel``).
* **The install helpers** hold no token, no path to a token value and no
  ``--token``, and never name the table (``TestTheHelpers``).

Run::

    uv run pytest tests/unit/test_machine_health_report.py -q
"""

from __future__ import annotations

import importlib.util
import io
import json
import logging
import plistlib
import re
import sys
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
        process_names=HOSTILE_NAMES,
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
        procs = [SimpleNamespace(info={"name": n}) for n in HOSTILE_NAMES]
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
        for pid, name in ((1, "systemd"), (2, "claude"), (3, "bash /home/alice/x")):
            (root / str(pid)).mkdir()
            (root / str(pid) / "comm").write_text(name + "\n", encoding="utf-8")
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
        assert mhr._CONTROL.pattern == agent_oauth.BOX_NOTE_CONTROL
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


# ── The label (rule B6) ─────────────────────────────────────────────────────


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
        assert "OnUnitActiveSec=1min" in timer

    def test_the_windows_task_runs_each_minute(self) -> None:
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        root = ET.parse(_HELPERS / "metorite-machine-health.xml").getroot()
        assert root.findtext(".//t:Repetition/t:Interval", namespaces=ns) == "PT1M"
        assert root.findtext(".//t:Exec/t:Command", namespaces=ns) == "pyw.exe"
        arguments = root.findtext(".//t:Exec/t:Arguments", namespaces=ns) or ""
        assert arguments.endswith('machine_health_report.py"')
        assert root.findtext(".//t:RunLevel", namespaces=ns) == "LeastPrivilege"

    def test_the_launchd_agent_runs_each_minute(self) -> None:
        with (_HELPERS / "com.metorite.machine-health.plist").open("rb") as fh:
            plist = plistlib.load(fh)
        assert plist["StartInterval"] == 60
        assert plist["ProgramArguments"][-1].endswith('machine_health_report.py"')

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
