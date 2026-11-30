#!/usr/bin/env python3
"""The machine health reporter (MCAP-1, Metorite task 4489, epic 4487).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-1.

**What it does.** A timer runs this file once a minute on each machine that
runs agents. It reads the memory, the CPU, the disk and the count of agent
sessions of the machine. It sends them to Metorite in ONE call of the MCP
tool ``report_box_health``, the one channel of SW-77a. The Agents map then
shows how much room each machine has.

**What leaves the machine.** Numbers, the closed OS word, the display label
and the version of this file. Nothing else: no process list, no command
line, no file name and no user name. :func:`collect` is pure, and it is the
one place that builds the call, so a test reads exactly what leaves.

**The env file.** On Linux and macOS it is
``~/.config/metorite/machine-health.env``. On Windows it is
``%APPDATA%\\Metorite\\machine-health.env``. It holds three lines:
``METORITE_MCP_URL``, ``METORITE_BOX_TOKEN`` and ``MACHINE_LABEL``. The
token is a box token with the scope ``box:runner`` only. The owner mints it
(MCAP-5).

**The token rules.**

1. On Linux and macOS, the script refuses to run when the mode of the env
   file is wider than 600. It never changes the mode itself.
2. On Windows, the env file must be in ``%APPDATA%\\Metorite``, and the ACL
   of that folder and of the file must name only the user.
3. No log line, error text or ``--debug`` line holds the token.
   :func:`_say` is the one place that writes a line, and it redacts first.
4. One POST of a JSON-RPC ``tools/call`` to ``METORITE_MCP_URL``, with a
   bearer header and a timeout of 10 seconds. A redirect is refused, so the
   token never goes to a second address. The script tries at most once in
   each minute of the clock, also after a failure.

**The label.** ``MACHINE_LABEL`` from the env file. With none, the host name
of the system, but only when it holds no ``\\``, ``/`` or ``@``. Otherwise
the OS word.

**The peaks.** A small state file keeps the samples of the last 15 minutes,
for ``mem_free_min_15m_mb`` and ``cpu_pct_peak_15m``. It keeps the CPU and
disk counters too, so the CPU use and the disk busy time cover the last
minute. The state file holds no token and never leaves the machine.

**Readings.** ``psutil`` when it is installed. On Linux without it, the
script reads ``/proc``. On Windows and macOS without it, the script sends
only what the standard library gives. A value that the OS cannot give goes
as null. The load of one minute is null on Windows, because Windows has no
load average.

Run::

    python3 scripts/machine_health_report.py            # one report
    python3 scripts/machine_health_report.py --dry-run  # print it, send nothing
    python3 scripts/machine_health_report.py --debug    # one report, more lines

The install helpers are in ``scripts/machine_health/``. MCAP-5 installs
them, because an install on a live machine is an owner act.

Fence: ``tests/unit/test_machine_health_report.py``.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import re
import socket
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: The version of this file. It leaves as ``reporter_version``.
REPORTER_VERSION = "1.0.0"
#: The MCP tool that takes the report: the one channel of SW-77a.
TOOL = "report_box_health"
#: The MCP version of the call. The edge is stateless and takes it.
MCP_PROTOCOL_VERSION = "2025-11-25"
#: Token rule 4: the timeout of the one POST, in seconds.
HTTP_TIMEOUT_S = 10
#: The most bytes of an answer that the script reads.
ANSWER_MAX_BYTES = 65536
#: The window of the peaks, in seconds (15 minutes).
PEAK_WINDOW_S = 900
#: A counter in the state file older than this is too old for a delta.
COUNTER_MAX_AGE_S = 300
#: The most samples in the state file.
SAMPLES_MAX = 60
#: The short CPU sample when no fresh counter is in the state file.
CPU_SAMPLE_S = 0.25

# ── The copies of the server bounds ─────────────────────────────────────────
# ``acb_auth.agent_oauth`` holds the one copy (``BOX_*``). This file runs on a
# machine that has no Metorite package, so it keeps literal copies, and
# ``tests/unit/test_machine_health_report.py`` pins them equal.
MB_MAX = 10_000_000
LOAD_MAX = 1000
SESSIONS_MAX = 1000
CPU_COUNT_MIN = 1
CPU_COUNT_MAX = 1024
PCT_MAX = 100
OS_WORDS: tuple[str, ...] = ("linux", "windows", "macos")
HOST_LABEL_MAX = 60
REPORTER_VERSION_MAX = 20
#: The control characters (the Unicode class Cc). A label with one is refused.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
#: A host name with one of these is not a label (rule B6 of §3.12.19).
_NOT_IN_A_HOST_LABEL = ("\\", "/", "@")

#: The process names that count as one agent session each. Only the count
#: leaves the machine. A name is compared after a trim and a case fold.
SESSION_NAMES: tuple[str, ...] = ("claude", "claude.exe")

#: The keys of the env file that the script reads. It ignores any other key.
ENV_KEYS: tuple[str, ...] = ("METORITE_MCP_URL", "METORITE_BOX_TOKEN", "MACHINE_LABEL")
#: Hosts where a plain ``http`` address is allowed: the local dev stack only.
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

#: Token rule 2. The SIDs, other than the user's own, that the ACL may name.
#: Empty: the ACL names only the user (§3.12.19).
WINDOWS_ACL_ALSO_ALLOWED: frozenset[str] = frozenset()

_MIB = 1024 * 1024
_LOG = logging.getLogger("machine_health_report")

#: The exit codes.
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2


class Refusal(Exception):
    """The script refuses to run. The text never holds the token."""


class SendFailed(Exception):
    """The one try did not land. The text never holds the token."""


# ── The one line writer (token rule 3) ──────────────────────────────────────

_SECRETS: list[str] = []


def _redact(text: str) -> str:
    """*text* with each secret of this run replaced."""
    for secret in _SECRETS:
        if secret:
            text = text.replace(secret, "[token]")
    return text


def _say(level: int, text: str) -> None:
    """The ONE place that writes a line. It redacts the token first."""
    _LOG.log(level, "%s", _redact(text))


def _keep_secret(value: str) -> None:
    if value and value not in _SECRETS:
        _SECRETS.append(value)


# ── The OS word and the places ──────────────────────────────────────────────


def os_word(platform: str = sys.platform) -> str:
    """The closed OS word of *platform*."""
    if platform.startswith("win"):
        return "windows"
    if platform == "darwin":
        return "macos"
    return "linux"


def env_path(word: str, environ: Mapping[str, str] = os.environ) -> Path:
    """The place of the env file on this OS."""
    if word == "windows":
        return Path(environ.get("APPDATA", "")) / "Metorite" / "machine-health.env"
    return (
        Path(environ.get("HOME", str(Path.home())))
        / ".config"
        / "metorite"
        / ("machine-health.env")
    )


def state_path(word: str, environ: Mapping[str, str] = os.environ) -> Path:
    """The place of the state file on this OS. It holds no token."""
    if word == "windows":
        base = environ.get("LOCALAPPDATA") or environ.get("APPDATA", "")
        return Path(base) / "Metorite" / "machine-health-state.json"
    home = environ.get("HOME", str(Path.home()))
    base = environ.get("XDG_STATE_HOME") or str(Path(home) / ".local" / "state")
    return Path(base) / "metorite" / "machine-health-state.json"


# ── Token rule 1: the mode on Linux and macOS ───────────────────────────────


def check_posix_mode(path: Path, mode: int | None = None) -> None:
    """Refuse when the mode of *path* is wider than 600. The script never
    changes the mode. *mode* is for a test."""
    if mode is None:
        mode = stat.S_IMODE(path.stat().st_mode)
    if mode & ~0o600:
        raise Refusal(
            f"The env file {path} has the mode {mode:03o}, which is wider than 600."
            f" Run: chmod 600 {path}"
        )


# ── Token rule 2: the ACL on Windows ────────────────────────────────────────

#: One ACE of a DACL: the type (``A`` allow, ``D`` deny), the flags and the
#: SID, as the SDDL string gives them.
Ace = tuple[str, str, str]


def aces_of_sddl(sddl: str) -> list[Ace] | None:
    """The ACEs of the DACL of *sddl*, or ``None``. ``None`` means "refuse":
    a null DACL (everyone has access), no DACL, or a DACL that this parser
    cannot read whole, such as a conditional ACE with its own parentheses."""
    start = sddl.find("D:")
    if start < 0:
        return None
    rest = sddl[start + 2 :]
    first = rest.find("(")
    flags = rest if first < 0 else rest[:first]
    if "NO_ACCESS_CONTROL" in flags or ")" in flags:
        return None
    out: list[Ace] = []
    at = len(flags)
    while at < len(rest) and rest[at] == "(":
        end = rest.find(")", at)
        if end < 0:
            return None
        body = rest[at + 1 : end]
        if "(" in body:
            return None
        parts = body.split(";")
        if len(parts) < 6:
            return None
        out.append((parts[0], parts[1], parts[5]))
        at = end + 1
    # The DACL must end here, or a SACL ("S:") must start. Anything else is a
    # part that the parser did not read, so the check refuses it.
    if at < len(rest) and not rest.startswith("S:", at):
        return None
    return out


def _flag_tokens(flags: str) -> set[str]:
    """The two-letter flags of an ACE: ``"OICIIO"`` is OI, CI and IO."""
    upper = flags.upper()
    return {upper[i : i + 2] for i in range(0, len(upper), 2)}


def acl_names_only_the_user(aces: Sequence[Ace] | None, user_sid: str) -> bool:
    """True when each ACE that gives access names *user_sid* (or a SID of
    :data:`WINDOWS_ACL_ALSO_ALLOWED`). A plain deny ACE (``D``) only narrows,
    and an inherit-only ACE (flag ``IO``) gives no access to this object.
    Each other ACE type counts as one that gives access. A null DACL is
    False."""
    if aces is None or not user_sid:
        return False
    allowed = {user_sid, *WINDOWS_ACL_ALSO_ALLOWED}
    for kind, flags, sid in aces:
        if kind.upper() == "D":
            continue
        if "IO" in _flag_tokens(flags):
            continue
        if sid not in allowed:
            return False
    return True


def check_windows_acl(
    path: Path,
    *,
    appdata: str,
    read_aces: Callable[[str], list[Ace] | None],
    user_sid: Callable[[], str],
) -> None:
    """Refuse unless *path* is in ``%APPDATA%\\Metorite`` and the ACL of that
    folder and of the file name only the user. The two readers come in as
    arguments, so a test gives a mocked path and mocked ACLs."""
    folder = Path(appdata) / "Metorite"
    if not appdata or os.path.normcase(str(path.parent)) != os.path.normcase(str(folder)):
        raise Refusal(f"The env file must be in {folder}.")
    sid = user_sid()
    for target in (folder, path):
        if not acl_names_only_the_user(read_aces(str(target)), sid):
            raise Refusal(
                f"The ACL of {target} names more than you. Give the folder an ACL"
                " that names only you, then run the script again."
            )


def _windows_read_aces(path: str) -> list[Ace] | None:  # pragma: no cover - Windows
    """The DACL of *path*, through ``advapi32``."""
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_info = advapi32.GetNamedSecurityInfoW
    get_info.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    get_info.restype = wintypes.DWORD
    to_string = advapi32.ConvertSecurityDescriptorToStringSecurityDescriptorW
    to_string.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(wintypes.ULONG),
    ]
    to_string.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    se_file_object, dacl_info, sddl_revision_1 = 1, 0x4, 1
    descriptor = ctypes.c_void_p()
    code = get_info(
        path, se_file_object, dacl_info, None, None, None, None, ctypes.byref(descriptor)
    )
    if code != 0:
        raise Refusal(f"Windows did not give the ACL of {path} (code {code}).")
    try:
        text = wintypes.LPWSTR()
        size = wintypes.ULONG()
        if not to_string(
            descriptor, sddl_revision_1, dacl_info, ctypes.byref(text), ctypes.byref(size)
        ):
            raise Refusal(f"Windows did not give the ACL of {path} as text.")
        try:
            return aces_of_sddl(text.value or "")
        finally:
            kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        kernel32.LocalFree(descriptor)


def _windows_user_sid() -> str:  # pragma: no cover - Windows
    """The SID of the user that runs the script, through ``advapi32``."""
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    token_query, token_user = 0x0008, 1
    handle = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), token_query, ctypes.byref(handle)
    ):
        raise Refusal("Windows did not give the user of this process.")
    try:
        size = wintypes.DWORD()
        advapi32.GetTokenInformation(handle, token_user, None, 0, ctypes.byref(size))
        buffer = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(handle, token_user, buffer, size, ctypes.byref(size)):
            raise Refusal("Windows did not give the user of this process.")
        sid_pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        text = wintypes.LPWSTR()
        if not advapi32.ConvertSidToStringSidW(sid_pointer, ctypes.byref(text)):
            raise Refusal("Windows did not give the user of this process.")
        try:
            return text.value or ""
        finally:
            kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        kernel32.CloseHandle(handle)


# ── The env file ────────────────────────────────────────────────────────────


def parse_env(text: str) -> dict[str, str]:
    """The known keys of an env file. A line that is not ``KEY=VALUE`` is a
    :class:`Refusal` that names the line number, never the line."""
    out: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key):
            raise Refusal(f"Line {number} of the env file is not KEY=VALUE.")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if key in ENV_KEYS:
            out[key] = value
            if key == "METORITE_BOX_TOKEN":
                _keep_secret(value)
    return out


def check_url(url: str) -> str:
    """*url* when it is ``https``, or ``http`` to this machine only. Plain
    ``http`` to another host would send the token in clear text."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme == "https" and host:
        return url
    if parts.scheme == "http" and host in _LOCAL_HOSTS:
        return url
    raise Refusal("METORITE_MCP_URL must be an https address.")


def read_env(
    path: Path,
    word: str,
    *,
    mode: int | None = None,
    appdata: str | None = None,
    read_aces: Callable[[str], list[Ace] | None] = _windows_read_aces,
    user_sid: Callable[[], str] = _windows_user_sid,
) -> dict[str, str]:
    """The env file, after the token rule of this OS. *mode*, *appdata*,
    *read_aces* and *user_sid* are for a test."""
    if not path.is_file():
        raise Refusal(f"No env file at {path}. MCAP-5 writes it.")
    if word == "windows":
        check_windows_acl(
            path,
            appdata=appdata if appdata is not None else os.environ.get("APPDATA", ""),
            read_aces=read_aces,
            user_sid=user_sid,
        )
    else:
        check_posix_mode(path, mode)
    return parse_env(path.read_text(encoding="utf-8"))


# ── The label (rule B6) ─────────────────────────────────────────────────────


def _good_label(value: str) -> bool:
    return 1 <= len(value) <= HOST_LABEL_MAX and not _CONTROL.search(value)


def choose_label(setting: str | None, host_name: str, word: str) -> str:
    """``MACHINE_LABEL``, else the host name when it holds no ``\\``, ``/``
    or ``@``, else the OS word."""
    label = (setting or "").strip()
    if label:
        if _good_label(label):
            return label
        _say(
            logging.WARNING,
            "MACHINE_LABEL is not a valid label. The script uses the host name or the OS word.",
        )
    host = (host_name or "").strip()
    if host and _good_label(host) and not any(c in host for c in _NOT_IN_A_HOST_LABEL):
        return host
    return word


# ── The readings ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Reading:
    """The raw readings of this machine at one moment. They stay on the
    machine. Only :func:`collect` reads them, and it keeps numbers only."""

    os_word: str
    host_name: str = ""
    mem_total_bytes: float | None = None
    mem_free_bytes: float | None = None
    cpu_count: int | None = None
    #: The CPU counters since boot: busy time and total time, in any unit.
    cpu_busy: float | None = None
    cpu_total: float | None = None
    #: The CPU use of a short sample, for a run with no fresh counter.
    cpu_pct_now: float | None = None
    load_1m: float | None = None
    #: The main volume. It never leaves the machine.
    disk_path: str = "/"
    disk_total_bytes: float | None = None
    disk_free_bytes: float | None = None
    #: The busy time of each disk since boot, in milliseconds. The names
    #: stay in the state file of the machine and never leave it.
    disk_busy_ms: Mapping[str, float] = field(default_factory=dict)
    #: The names of the processes. Only their count of sessions leaves.
    process_names: Sequence[str] = ()


def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _mb(value: Any) -> int | None:
    """Bytes as whole MB from 0 to :data:`MB_MAX`, else ``None``."""
    number = _finite(value)
    if number is None or number < 0:
        return None
    mb = int(number // _MIB)
    return mb if mb <= MB_MAX else None


def _pct(value: Any) -> float | None:
    """A percent from 0 to 100 with one decimal, else ``None``. A value a
    little out of range from a counter step is held to the range."""
    number = _finite(value)
    if number is None or number < -1 or number > PCT_MAX + 1:
        return None
    return round(min(max(number, 0.0), float(PCT_MAX)), 1)


def _int_in(value: Any, low: int, high: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if low <= value <= high else None


def count_sessions(names: Sequence[Any]) -> int:
    """The count of agent sessions in *names*. Only this count leaves."""
    wanted = set(SESSION_NAMES)
    found = sum(1 for n in names if isinstance(n, str) and n.strip().lower() in wanted)
    return min(found, SESSIONS_MAX)


def _counter(state: Mapping[str, Any], now: float) -> tuple[float, float] | None:
    """The CPU counter of the state file, when it is fresh."""
    cpu = state.get("cpu")
    if not isinstance(cpu, list) or len(cpu) != 3:
        return None
    busy, total, at = (_finite(v) for v in cpu)
    if busy is None or total is None or at is None:
        return None
    if not 0 < now - at <= COUNTER_MAX_AGE_S:
        return None
    return busy, total


def _cpu_pct(reading: Reading, state: Mapping[str, Any], now: float) -> float | None:
    """The mean CPU use since the last run (about one minute), else the short
    sample of this run."""
    before = _counter(state, now)
    busy, total = _finite(reading.cpu_busy), _finite(reading.cpu_total)
    if before is not None and busy is not None and total is not None:
        d_total = total - before[1]
        if d_total > 0:
            return _pct(100.0 * (busy - before[0]) / d_total)
    return _pct(reading.cpu_pct_now)


def _disk_busy_pct(reading: Reading, state: Mapping[str, Any], now: float) -> float | None:
    """The busy time of the busiest disk since the last run, in percent.
    Best effort: ``None`` with no fresh counter."""
    disk = state.get("disk")
    if not isinstance(disk, dict) or not reading.disk_busy_ms:
        return None
    at = _finite(disk.get("at"))
    before = disk.get("busy")
    if at is None or not isinstance(before, dict) or not 0 < now - at <= COUNTER_MAX_AGE_S:
        return None
    span_ms = (now - at) * 1000.0
    best: float | None = None
    for name, value in reading.disk_busy_ms.items():
        old, new = _finite(before.get(name)), _finite(value)
        if old is None or new is None or new < old:
            continue
        share = 100.0 * (new - old) / span_ms
        best = share if best is None else max(best, share)
    return None if best is None else _pct(min(best, float(PCT_MAX)))


def _window(state: Mapping[str, Any], now: float) -> list[tuple[float, int | None, float | None]]:
    """The samples of the state file in the last 15 minutes."""
    out = []
    samples = state.get("samples")
    for item in samples if isinstance(samples, list) else ():
        if not isinstance(item, list) or len(item) != 3:
            continue
        at = _finite(item[0])
        if at is None or not 0 <= now - at <= PEAK_WINDOW_S:
            continue
        mem = _int_in(item[1], 0, MB_MAX)
        cpu = _finite(item[2])
        out.append((at, mem, None if cpu is None else _pct(cpu)))
    return out


def collect(
    reading: Reading, state: Mapping[str, Any], *, now: float, label: str
) -> dict[str, Any]:
    """The arguments of ``report_box_health``: the ONE dict that leaves the
    machine. Pure: no I/O and no clock. Each value is a number in its server
    bound, a closed word, the label or the version. A value out of its bound
    goes as null, so one bad reading never fails the whole report."""
    word = reading.os_word if reading.os_word in OS_WORDS else None
    mem_free = _mb(reading.mem_free_bytes)
    cpu_pct = _cpu_pct(reading, state, now)
    window = _window(state, now)
    mems = [m for _, m, _ in window if m is not None] + ([mem_free] if mem_free is not None else [])
    cpus = [c for _, _, c in window if c is not None] + ([cpu_pct] if cpu_pct is not None else [])
    load = _finite(reading.load_1m)
    if word == "windows" or load is None or not 0 <= load <= LOAD_MAX:
        load = None
    return {
        "mem_free_mb": mem_free,
        "disk_free_mb": _mb(reading.disk_free_bytes),
        "load_1m": None if load is None else round(load, 2),
        "sessions": count_sessions(reading.process_names),
        "mem_total_mb": _mb(reading.mem_total_bytes),
        "mem_free_min_15m_mb": min(mems) if mems else None,
        "cpu_count": _int_in(reading.cpu_count, CPU_COUNT_MIN, CPU_COUNT_MAX),
        "cpu_pct": cpu_pct,
        "cpu_pct_peak_15m": max(cpus) if cpus else None,
        "disk_total_mb": _mb(reading.disk_total_bytes),
        "disk_busy_pct": _disk_busy_pct(reading, state, now),
        "os": word,
        "host_label": label if _good_label(label) else word,
        "reporter_version": REPORTER_VERSION,
    }


def remember(
    state: Mapping[str, Any], reading: Reading, payload: Mapping[str, Any], *, now: float
) -> dict[str, Any]:
    """The next state: the counters of this run and the samples of the last
    15 minutes. Pure. It holds numbers and the disk names of this machine."""
    samples = [[at, mem, cpu] for at, mem, cpu in _window(state, now)]
    samples.append([now, payload.get("mem_free_mb"), payload.get("cpu_pct")])
    out: dict[str, Any] = {"v": 1, "samples": samples[-SAMPLES_MAX:]}
    last_try = _finite(state.get("last_try"))
    if last_try is not None:
        out["last_try"] = last_try
    busy, total = _finite(reading.cpu_busy), _finite(reading.cpu_total)
    if busy is not None and total is not None:
        out["cpu"] = [busy, total, now]
    disks = {str(k): v for k, v in reading.disk_busy_ms.items() if _finite(v) is not None}
    if disks:
        out["disk"] = {"at": now, "busy": disks}
    return out


def tried_this_minute(state: Mapping[str, Any], now: float) -> bool:
    """Token rule 4: True when a try already went out in this minute of the
    clock. The script then sends nothing."""
    last = _finite(state.get("last_try"))
    return last is not None and int(last // 60) == int(now // 60)


# ── The readers (I/O) ───────────────────────────────────────────────────────


def _share(
    busy0: float | None, total0: float | None, busy1: float | None, total1: float | None
) -> float | None:
    """The CPU use between two counters, in percent, else ``None``."""
    if busy0 is None or total0 is None or busy1 is None or total1 is None:
        return None
    if total1 - total0 <= 0:
        return None
    return 100.0 * (busy1 - busy0) / (total1 - total0)


def _cpu_counters(psutil: Any) -> tuple[float | None, float | None]:
    """``(busy, total)`` CPU time since boot, as ``psutil.cpu_percent`` counts
    them: guest time is in user time already, and iowait is idle."""
    times = psutil.cpu_times()
    values = times._asdict()
    total = sum(float(v) for v in values.values())
    total -= float(values.get("guest", 0.0)) + float(values.get("guest_nice", 0.0))
    idle = float(values.get("idle", 0.0)) + float(values.get("iowait", 0.0))
    return total - idle, total


def read_with_psutil(
    psutil: Any, word: str, disk_path: str, sleep: Callable[[float], None] = time.sleep
) -> Reading:
    """The readings through ``psutil``."""
    memory = psutil.virtual_memory()
    usage = psutil.disk_usage(disk_path)
    busy0, total0 = _cpu_counters(psutil)
    sleep(CPU_SAMPLE_S)
    busy1, total1 = _cpu_counters(psutil)
    now_pct = _share(busy0, total0, busy1, total1)
    disks: dict[str, float] = {}
    try:
        counters = psutil.disk_io_counters(perdisk=True) or {}
    except Exception:
        counters = {}
    for name, counter in counters.items():
        busy_ms = getattr(counter, "busy_time", None)
        if busy_ms is not None:
            disks[str(name)] = float(busy_ms)
    names: list[str] = []
    for proc in psutil.process_iter(["name"]):
        info = getattr(proc, "info", None) or {}
        names.append(str(info.get("name") or ""))
    load = None
    if word != "windows" and hasattr(os, "getloadavg"):
        load = os.getloadavg()[0]
    return Reading(
        os_word=word,
        host_name=socket.gethostname(),
        mem_total_bytes=memory.total,
        mem_free_bytes=memory.available,
        cpu_count=psutil.cpu_count(logical=True),
        cpu_busy=busy1,
        cpu_total=total1,
        cpu_pct_now=now_pct,
        load_1m=load,
        disk_path=disk_path,
        disk_total_bytes=usage.total,
        disk_free_bytes=usage.free,
        disk_busy_ms=disks,
        process_names=names,
    )


def _proc_cpu(root: Path) -> tuple[float | None, float | None]:
    first = (root / "stat").read_text(encoding="utf-8").splitlines()[0].split()
    if first[0] != "cpu":
        return None, None
    ticks = [float(v) for v in first[1:]]
    # user nice system idle iowait irq softirq steal guest guest_nice
    total = sum(ticks[:8])
    idle = ticks[3] + (ticks[4] if len(ticks) > 4 else 0.0)
    return total - idle, total


def read_from_proc(
    root: Path = Path("/proc"), disk_path: str = "/", sleep: Callable[[float], None] = time.sleep
) -> Reading:
    """The readings of Linux from ``/proc``, when ``psutil`` is not installed.
    *root* is for a test."""
    info: dict[str, float] = {}
    for line in (root / "meminfo").read_text(encoding="utf-8").splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            info[key.strip()] = float(parts[0]) * 1024.0
    busy0, total0 = _proc_cpu(root)
    sleep(CPU_SAMPLE_S)
    busy1, total1 = _proc_cpu(root)
    now_pct = _share(busy0, total0, busy1, total1)
    disks: dict[str, float] = {}
    diskstats = root / "diskstats"
    if diskstats.is_file():
        for line in diskstats.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 13 and parts[12].isdigit():
                disks[parts[2]] = float(parts[12])
    names: list[str] = []
    for entry in root.iterdir():
        if entry.name.isdigit():
            try:
                names.append((entry / "comm").read_text(encoding="utf-8").strip())
            except OSError:
                continue
    total_disk = free_disk = None
    if hasattr(os, "statvfs"):
        vfs = os.statvfs(disk_path)
        total_disk, free_disk = vfs.f_blocks * vfs.f_frsize, vfs.f_bavail * vfs.f_frsize
    loadavg = root / "loadavg"
    load = float(loadavg.read_text(encoding="utf-8").split()[0]) if loadavg.is_file() else None
    return Reading(
        os_word="linux",
        host_name=socket.gethostname(),
        mem_total_bytes=info.get("MemTotal"),
        mem_free_bytes=info.get("MemAvailable"),
        cpu_count=os.cpu_count(),
        cpu_busy=busy1,
        cpu_total=total1,
        cpu_pct_now=now_pct,
        load_1m=load,
        disk_path=disk_path,
        disk_total_bytes=total_disk,
        disk_free_bytes=free_disk,
        disk_busy_ms=disks,
        process_names=names,
    )


def read_from_stdlib(word: str, disk_path: str) -> Reading:
    """The few readings of the standard library, on Windows or macOS with no
    ``psutil``. Each other value goes as null."""
    import shutil

    usage = shutil.disk_usage(disk_path)
    load = os.getloadavg()[0] if word == "macos" and hasattr(os, "getloadavg") else None
    return Reading(
        os_word=word,
        host_name=socket.gethostname(),
        cpu_count=os.cpu_count(),
        load_1m=load,
        disk_path=disk_path,
        disk_total_bytes=usage.total,
        disk_free_bytes=usage.free,
    )


def main_disk(word: str, environ: Mapping[str, str] = os.environ) -> str:
    """The main volume: the system drive on Windows, else ``/``."""
    if word == "windows":
        return environ.get("SystemDrive", "C:") + "\\"
    return "/"


def read_machine(word: str) -> Reading:  # pragma: no cover - reads the real machine
    disk = main_disk(word)
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        if word == "linux":
            return read_from_proc(disk_path=disk)
        return read_from_stdlib(word, disk)
    return read_with_psutil(psutil, word, disk)


# ── The state file ──────────────────────────────────────────────────────────


def load_state(path: Path) -> dict[str, Any]:
    """The state file, or an empty state when it is missing or broken."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path: Path, state: Mapping[str, Any]) -> None:
    """Write the state file whole: a temp file, then a replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(state), encoding="utf-8")
    os.replace(temp, path)


# ── The transport (token rule 4) ────────────────────────────────────────────


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would take the bearer header to a second address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def _open(request: urllib.request.Request, timeout: float) -> Any:
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=timeout)


def rpc_body(payload: Mapping[str, Any]) -> dict[str, Any]:
    """The JSON-RPC ``tools/call`` of ``report_box_health``. A null value
    stays out: the edge reads a missing value as null."""
    arguments = {k: v for k, v in payload.items() if v is not None}
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": TOOL, "arguments": arguments},
    }


def _answer(raw: str) -> Any:
    """The JSON-RPC message of an answer: JSON, or the last ``data:`` line of
    an event stream."""
    text = raw.strip()
    if text.startswith("{"):
        return json.loads(text)
    data = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    return json.loads(data[-1]) if data else None


def send(
    url: str,
    token: str,
    payload: Mapping[str, Any],
    *,
    opener: Callable[[urllib.request.Request, float], Any] = _open,
) -> str:
    """ONE POST of the report. The time Metorite stored it, or
    :class:`SendFailed` with a text that holds no token."""
    _keep_secret(token)
    request = urllib.request.Request(
        url,
        data=json.dumps(rpc_body(payload)).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            "User-Agent": f"metorite-machine-health/{REPORTER_VERSION}",
        },
    )
    request.add_unredirected_header("Authorization", f"Bearer {token}")
    try:
        with opener(request, HTTP_TIMEOUT_S) as response:
            raw = response.read(ANSWER_MAX_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise SendFailed(f"Metorite answered HTTP {exc.code}.") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise SendFailed(f"The call did not reach Metorite ({type(exc).__name__}).") from None
    try:
        message = _answer(raw)
    except ValueError:
        raise SendFailed("Metorite gave an answer that is not JSON.") from None
    if not isinstance(message, dict):
        raise SendFailed("Metorite gave no answer.")
    if "error" in message:
        code = (message.get("error") or {}).get("code")
        raise SendFailed(f"Metorite refused the call (JSON-RPC error {code}).")
    result = message.get("result") or {}
    if result.get("isError"):
        texts = [
            str(p.get("text", ""))[:200] for p in result.get("content") or [] if isinstance(p, dict)
        ]
        raise SendFailed("Metorite refused the report: " + " ".join(texts))
    content = result.get("structuredContent") or {}
    return str(content.get("reported_at") or "")


# ── The run ─────────────────────────────────────────────────────────────────


def _setup_logging(debug: bool) -> None:
    """One handler to the stderr of this run. Each line comes from
    :func:`_say`, so it is redacted already."""
    for old in list(_LOG.handlers):
        _LOG.removeHandler(old)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s machine-health: %(message)s"))
    _LOG.addHandler(handler)
    _LOG.setLevel(logging.DEBUG if debug else logging.INFO)


def _redacted_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"


def run(
    *,
    debug: bool = False,
    dry_run: bool = False,
    word: str | None = None,
    env: Path | None = None,
    state_file: Path | None = None,
    clock: Callable[[], float] = time.time,
    reader: Callable[[str], Reading] = read_machine,
    env_reader: Callable[[Path, str], dict[str, str]] = read_env,
    sender: Callable[..., str] = send,
) -> int:
    """One run. Each argument after *dry_run* is for a test."""
    word = word or os_word()
    env = env or env_path(word)
    state_file = state_file or state_path(word)
    settings: dict[str, str] = {}
    if env.exists() or not dry_run:
        settings = env_reader(env, word)
    url = settings.get("METORITE_MCP_URL", "")
    token = settings.get("METORITE_BOX_TOKEN", "")
    if not dry_run:
        if not token:
            raise Refusal("The env file holds no METORITE_BOX_TOKEN.")
        if not url:
            raise Refusal("The env file holds no METORITE_MCP_URL.")
        check_url(url)
    now = clock()
    state = load_state(state_file)
    if not dry_run and tried_this_minute(state, now):
        _say(logging.INFO, "A try went out in this minute. The script sends nothing.")
        return EXIT_OK
    reading = reader(word)
    label = choose_label(settings.get("MACHINE_LABEL"), reading.host_name, word)
    payload = collect(reading, state, now=now, label=label)
    if dry_run:
        print(json.dumps(rpc_body(payload)["params"]["arguments"], indent=2, sort_keys=True))
        return EXIT_OK
    next_state = remember(state, reading, payload, now=now)
    next_state["last_try"] = now
    save_state(state_file, next_state)
    _say(logging.DEBUG, f"POST {_redacted_url(url)} {json.dumps(rpc_body(payload))}")
    reported = sender(url, token, payload)
    _say(logging.INFO, f"Metorite stored the report at {reported or 'an unknown time'}.")
    return EXIT_OK


def main(argv: Sequence[str] | None = None, **for_a_test: Any) -> int:
    """Parse *argv* and do one run. Each line goes through :func:`_say`, and
    no error leaves as a traceback. *for_a_test* goes to :func:`run`."""
    parser = argparse.ArgumentParser(
        description="Send the health of this machine to Metorite (MCAP-1). The env"
        f" file is {env_path(os_word())}."
    )
    parser.add_argument("--debug", action="store_true", help="Write more lines. Never the token.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the report and send nothing. No token is needed.",
    )
    args = parser.parse_args(argv)
    _setup_logging(args.debug)
    try:
        return run(debug=args.debug, dry_run=args.dry_run, **for_a_test)
    except Refusal as exc:
        _say(logging.ERROR, str(exc))
        return EXIT_REFUSED
    except SendFailed as exc:
        _say(logging.ERROR, str(exc))
        return EXIT_FAILED
    except Exception as exc:
        _say(logging.ERROR, f"The report failed ({type(exc).__name__}).")
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
