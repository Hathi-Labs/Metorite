#!/usr/bin/env python3
"""The machine health reporter (MCAP-1, Metorite task 4489, epic 4487).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.19, MCAP-1.

**What it does.** A timer runs this file once a minute on each machine that
runs agents. It reads the memory, the CPU, the disk and the count of agent
sessions of the machine. It sends them to Metorite in ONE call of the MCP
tool ``report_box_health``, the one channel of SW-77a. The Agents map then
shows how much room each machine has.

**What leaves the machine.** Numbers, the closed OS word, the display label
and the version of this file. LIMIT-1b (§3.12.20) adds the open Claude
limits of the lanes: the closed kind, two times, a masked account such as
``a***@example.com`` and the lane names. FLEET-3 adds the kind
``signed_out`` and its closed words ``claude`` and ``metorite``. Nothing
else: no process list, no
command line, no file name, no user name, no raw address, no token and no
error text. :func:`collect` is pure, and it is the one place that builds the
call, so a test reads exactly what leaves.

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
   each minute of the clock, also after a failure. FLEET-3 (D9) adds one
   exception: when Metorite refuses a report that holds a ``signed_out``
   item, the script sends the same report once more without that item. A
   server from before FLEET-3 then still stores the report.

**The label.** ``MACHINE_LABEL`` from the env file. With none,
``METORITE_HOST`` of ``~/.config/metorite/machine.env``, the name that a
session notice sends as ``host`` (LIMIT-1b, §3.12.20 rule 5). With none, the
host name of the system, but only when it holds no ``\\``, ``/`` or ``@``.
Otherwise the OS word (§3.12.19, "The label"). A label refuses a control
character (Cc) and a format character (Cf), such as a bidi override.

**The limits (LIMIT-1b).** The lane keeper writes ``~/lanes/limit-state.json``
(``MACHINE_LIMIT_STATE`` names another place). The script adds its
``limits`` to the report. A file that is absent, damaged or older than 30
minutes adds no field, and the server then keeps what it has. An open limit
also sets ``quota_state`` to ``limited``. An item that the server bounds
would refuse drops out, so one bad item never fails the whole report.
FLEET-3 (task 5083): a ``signed_out`` item does not set ``quota_state``.
When its ``sign_in`` holds ``claude``, the report sets ``sign_in_state`` to
``signed_out``.

**The accounts (FLEET-8, task 5089, §3.14 rules F2 to F4).** When ``hub``
(claude-hub) is on the PATH, the script runs ``hub status --json`` with a
timeout of 20 seconds and adds ``accounts``: for each login, the 12-hex hub
id, the provider, the plan, the live mark, the two use percents, the two
reset times and one closed word for a usage error (:func:`clean_accounts`).
An item with no good id drops out, and at most 8 go. No address, no token
and no hub text leaves the machine. With no ``hub``, or a ``hub`` that fails,
the report holds no ``accounts``, and the server keeps what it has.

**The idle counts (MCAP-5b, task 5123).** The script reads
``~/lanes/idle-work.tsv`` (``MACHINE_IDLE_REPORT`` names another place), the
newest run of ``scripts/idle_work.py``, and adds ``idle_counts``: for each
state S1 to S7 and UNKNOWN, how many lines `would` or `did`. A file that is
absent, damaged or older than 2.5 hours adds no field. The rule equals the one
of ``scripts/home_server/box_health.sh`` (a test holds them equal). The route
sets every column from the newest report, so ONE script sends for a box.
``box_health.sh`` sends nothing when ``machine-health.env`` exists and the
sent-stamp ``machine-health.sent`` (beside the state file) is under 5 minutes
old. The script writes the stamp after each accepted send. A fresh
limit file also sets ``quota_state`` to ``ok`` when no limit is open.

**Sessions.** The count of the processes named ``claude`` or ``claude.exe``.
The Claude desktop app does not count: a process under its install folder,
a process named ``Claude`` (macOS) and an Electron child (``--type=``) are
left out. The names, paths and command lines stay on the machine, and only
the count leaves. With no process list, ``sessions`` is null, never zero.

**The deadline.** A watchdog ends the whole run after 45 seconds, DNS too,
so a hung run never blocks the next start of the timer.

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
    python3 scripts/machine_health_report.py --log-file PATH  # lines to a file

The install helpers are in ``scripts/machine_health/``. MCAP-5 installs
them, because an install on a live machine is an owner act.

Fence: ``tests/unit/test_machine_health_report.py``.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import functools
import json
import logging
import logging.handlers
import math
import os
import re
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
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
#: The deadline of the whole run, DNS included. The timer starts the next
#: run after 60 seconds, so a run that hangs ends before then.
DEADLINE_S = 45
#: ``--log-file``: the most bytes of the file, and one old copy.
LOG_FILE_MAX_BYTES = 1_000_000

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
#: The Unicode categories that a label refuses: control (Cc) and format (Cf).
#: A copy of ``agent_oauth.BOX_TEXT_REFUSED_CATEGORIES``.
TEXT_REFUSED_CATEGORIES: tuple[str, ...] = ("Cc", "Cf")
#: A host name with one of these is not a label (§3.12.19, "The label").
_NOT_IN_A_HOST_LABEL = ("\\", "/", "@")
#: LIMIT-1b (§3.12.20). Copies of ``agent_oauth.BOX_LIMIT_*``: the kinds, the
#: most items, the most lanes, the longest lane, and the shapes of a time and
#: of a masked account.
LIMIT_KINDS: tuple[str, ...] = ("subscription", "api_credits", "signed_out")
LIMITS_MAX = 3
#: FLEET-3. Copies of ``agent_oauth.BOX_LIMIT_SIGNED_OUT`` and
#: ``agent_oauth.BOX_LIMIT_SIGN_INS``: the kind that takes ``sign_in``, and
#: its closed words.
LIMIT_SIGNED_OUT = "signed_out"
LIMIT_SIGN_INS: tuple[str, ...] = ("claude", "metorite")
LIMIT_LANES_MAX = 32
LIMIT_LANE_MAX = 40
#: A lane with one of these drops out. A copy of
#: ``agent_oauth.BOX_LIMIT_LANE_REFUSED``: an ``@`` could carry an address.
LIMIT_LANE_REFUSED = "@"
LIMIT_TIME_PATTERN = (
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
    r"(?:Z|[+-][0-9]{2}:[0-9]{2})"
)
ACCOUNT_MASKED_PATTERN = r"[A-Za-z0-9._%+-][*]{3}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?"
#: A limit state file older than this adds no field (30 minutes).
LIMIT_STATE_MAX_AGE_S = 1800
#: The state file of the lane keeper (LIMIT-1a), and the env key that moves it.
LIMIT_STATE_ENV = "MACHINE_LIMIT_STATE"
LIMIT_STATE_DEFAULT = Path("lanes") / "limit-state.json"
#: The machine file of a session notice (``.claude/hooks/machine-notice.mjs``).
MACHINE_ENV = Path(".config") / "metorite" / "machine.env"

#: The process names that count as one agent session each. Only the count
#: leaves the machine. A name is compared after a trim and a case fold.
SESSION_NAMES: tuple[str, ...] = ("claude", "claude.exe")
#: The Claude desktop app is not an agent session. On Windows it runs
#: ``claude.exe`` from one of these folders, and on macOS from its app bundle.
#: The parts are compared in lower case, with ``/`` for each separator.
DESKTOP_APP_PATH_PARTS: tuple[str, ...] = (
    "/windowsapps/claude_",
    "/anthropicclaude/",
    "/claude.app/",
)
#: The name of the main process of the desktop app on macOS. Case counts:
#: the command line tool is ``claude``.
DESKTOP_APP_NAMES: tuple[str, ...] = ("Claude",)
#: An Electron child process of the desktop app holds this in its command line.
ELECTRON_CHILD_FLAG = "--type="

#: The keys of the env file that the script reads. It ignores any other key.
ENV_KEYS: tuple[str, ...] = (
    "METORITE_MCP_URL",
    "METORITE_BOX_TOKEN",
    "MACHINE_LABEL",
    "MACHINE_LIMIT_STATE",
    "MACHINE_IDLE_REPORT",
)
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


class ReportRefused(SendFailed):
    """FLEET-3 (D9). Metorite refused a VALUE of the report: an input error of
    the edge, the edge text of the gateway 422, or a JSON-RPC error of invalid
    params. A server from before FLEET-3 refuses a ``signed_out`` item this
    way. A busy or capped answer is NOT this class: a second report without
    the item would read as a recovery."""


#: The parts of the edge texts that refuse a value. The first starts each
#: input error, and the second is in the text of the gateway 422.
PAYLOAD_REFUSALS = ("The input ", "refused a value of the heartbeat")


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
    return parse_env(decode_env(path.read_bytes()))


#: The text that refuses an env file that is not UTF-8.
TEXT_ENV_NOT_UTF8 = "Save machine-health.env as UTF-8."


def decode_env(raw: bytes) -> str:
    """The text of the env file. UTF-8, with or without the BOM that
    ``Set-Content -Encoding UTF8`` of PowerShell 5.1 writes. A UTF-16 file
    (``FF FE`` or ``FE FF``) or bytes that are not UTF-8 get one clear line."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise Refusal(TEXT_ENV_NOT_UTF8)
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refusal(TEXT_ENV_NOT_UTF8) from None


# ── The label (§3.12.19, "The label") ───────────────────────────────────────


def text_refused(value: str) -> bool:
    """True when *value* holds a control (Cc) or a format (Cf) character. A
    format character, such as a bidi override, could spoof a label."""
    return any(unicodedata.category(c) in TEXT_REFUSED_CATEGORIES for c in value)


def _good_label(value: str) -> bool:
    return 1 <= len(value) <= HOST_LABEL_MAX and not text_refused(value)


def choose_label(
    setting: str | None, host_name: str, word: str, declared: str | None = None
) -> str:
    """``MACHINE_LABEL``, else *declared* (``METORITE_HOST`` of
    ``machine.env``, LIMIT-1b), else the host name when it holds no ``\\``,
    ``/`` or ``@``, else the OS word."""
    label = (setting or "").strip()
    if label:
        if _good_label(label):
            return label
        _say(
            logging.WARNING,
            "MACHINE_LABEL is not a valid label. The script uses the host name or the OS word.",
        )
    host = (declared or "").strip()
    if host and _good_label(host):
        return host
    host = (host_name or "").strip()
    if host and _good_label(host) and not any(c in host for c in _NOT_IN_A_HOST_LABEL):
        return host
    return word


def machine_host(text: str, environ: Mapping[str, str] = os.environ) -> str | None:
    """``METORITE_HOST`` as the session notice reads it
    (``.claude/hooks/machine-notice.mjs``): the environment wins over the
    file text, a control character drops out, and the name stops at 60
    characters. ``None`` when neither holds one. Pure."""
    found = environ.get("METORITE_HOST") or ""
    if not found:
        for raw in text.splitlines():
            line = re.sub(r"\s+#.*$", "", raw).strip()
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=\s*(.*)", line)
            if match and match.group(1) == "METORITE_HOST":
                found = re.sub(r"^(['\"])(.*)\1$", r"\2", match.group(2)).strip()
    clean = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", found).strip()
    return clean[:HOST_LABEL_MAX] or None


def read_machine_host(environ: Mapping[str, str] = os.environ) -> str | None:
    """``METORITE_HOST`` of ``~/.config/metorite/machine.env``, the name that
    a session sends as ``host``. ``None`` when the file and the environment
    name none. A file that cannot be read counts as absent."""
    home = Path(environ.get("HOME") or environ.get("USERPROFILE") or str(Path.home()))
    try:
        text = (home / MACHINE_ENV).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        text = ""
    return machine_host(text, environ)


# ── The limits (LIMIT-1b, agent_coordination.md §3.12.20) ───────────────────

_LIMIT_TIME = re.compile(LIMIT_TIME_PATTERN)
_ACCOUNT_MASKED = re.compile(ACCOUNT_MASKED_PATTERN)


def _limit_time(value: Any) -> float | None:
    """An ISO time of the state file as epoch seconds, else ``None``. A time
    near the edge of the calendar has no UTC time, so the server refuses it
    (``agent_oauth.box_limit_time``). It gives ``None`` too, so its item
    drops out and the report still goes."""
    if not isinstance(value, str) or not _LIMIT_TIME.fullmatch(value):
        return None
    try:
        when = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return when.astimezone(datetime.timezone.utc).timestamp()  # noqa: UP017 (old Python on a box)
    except (ValueError, OverflowError):
        return None


def clean_limits(state: Any, now: float) -> list[dict[str, Any]] | None:
    """The ``limits`` of the report from the state file of the lane keeper,
    or ``None`` for no field. Pure.

    ``None`` when the state is not version 1, has no list, or its
    ``updated_at`` is older than 30 minutes or not a time. An item that the
    server bounds would refuse drops out: a kind outside the list, a second
    item of one kind, or a ``since`` that is not a time. A bad ``resets_at``
    or ``account_masked`` goes as null, and a bad lane (one with an ``@``
    too) drops out. At most 3 items and 32 lanes in each. FLEET-3: a
    ``signed_out`` item keeps the closed words of its ``sign_in``, sorted
    and each once. No other kind holds the key."""
    if not isinstance(state, dict) or state.get("version") != 1:
        return None
    updated = _limit_time(state.get("updated_at"))
    if updated is None or not 0 <= now - updated <= LIMIT_STATE_MAX_AGE_S:
        return None
    items = state.get("limits")
    if not isinstance(items, list):
        return None
    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        since = item.get("since")
        if kind not in LIMIT_KINDS or any(o["kind"] == kind for o in out):
            continue
        if _limit_time(since) is None:
            continue
        resets = item.get("resets_at")
        masked = item.get("account_masked")
        found = item.get("lanes")
        lanes: list[Any] = found if isinstance(found, list) else []
        good = [
            lane
            for lane in lanes
            if isinstance(lane, str)
            and 1 <= len(lane) <= LIMIT_LANE_MAX
            and not text_refused(lane)
            and not any(c in lane for c in LIMIT_LANE_REFUSED)
        ]
        clean: dict[str, Any] = {
            "kind": kind,
            "since": since,
            "resets_at": resets if _limit_time(resets) is not None else None,
            "account_masked": (
                masked if isinstance(masked, str) and _ACCOUNT_MASKED.fullmatch(masked) else None
            ),
            "lanes": list(dict.fromkeys(good))[:LIMIT_LANES_MAX],
        }
        signs = item.get("sign_in")
        if kind == LIMIT_SIGNED_OUT and isinstance(signs, list):
            words = sorted({w for w in signs if isinstance(w, str) and w in LIMIT_SIGN_INS})
            if words:
                clean["sign_in"] = words
        out.append(clean)
    return out[:LIMITS_MAX]


# ── The accounts (FLEET-8, agent_coordination.md §3.14 F2 to F4) ────────────
#: Copies of ``agent_oauth.BOX_ACCOUNT*``: the most items, the shape of a hub
#: id and of a plan, the providers and the closed words of a usage error.
#: ``tests/unit/test_machine_health_report.py`` pins them equal.
ACCOUNTS_MAX = 8
ACCOUNT_ID_PATTERN = r"[0-9a-f]{12}"
ACCOUNT_PLAN_PATTERN = r"[A-Za-z0-9 ._-]{1,40}"
ACCOUNT_PROVIDERS: tuple[str, ...] = ("claude", "codex", "gemini")
ACCOUNT_USAGE_ERRORS: tuple[str, ...] = (
    "signed_out", "token_expired", "renewing", "unreachable", "unavailable")
#: The texts of ``usageError`` of ``hub status --json``, each as its word.
#: "Usage service answered NNN" and each other text read ``unavailable``.
HUB_USAGE_ERROR_WORDS: Mapping[str, str] = {
    "Not signed in": "signed_out",
    "Sign in again": "signed_out",
    "Token expired": "token_expired",
    "Token renews on the next request": "renewing",
    "Usage service unreachable": "unreachable",
    "Usage unavailable": "unavailable",
}
#: The timeout of ``hub status --json``, in seconds.
HUB_TIMEOUT_S = 20
#: The most bytes of the hub answer that the script reads.
HUB_ANSWER_MAX_BYTES = 1 << 20
_ACCOUNT_ID = re.compile(ACCOUNT_ID_PATTERN)
_ACCOUNT_PLAN = re.compile(ACCOUNT_PLAN_PATTERN)


def _account_pct(window: Any) -> float | int | None:
    """The ``pct`` of a hub window as a number from 0 to 100, else ``None``."""
    pct = window.get("pct") if isinstance(window, dict) else None
    if isinstance(pct, bool) or not isinstance(pct, (int, float)):
        return None
    return pct if math.isfinite(pct) and 0 <= pct <= PCT_MAX else None


def _account_reset(window: Any) -> str | None:
    """The ``resetsAt`` of a hub window when it is a good time, else ``None``."""
    when = window.get("resetsAt") if isinstance(window, dict) else None
    return when if _limit_time(when) is not None else None


def _usage_word(text: Any) -> str | None:
    """The closed word of a hub ``usageError``, or ``None`` for no error."""
    if text is None:
        return None
    return HUB_USAGE_ERROR_WORDS.get(text, "unavailable") if isinstance(text, str) \
        else "unavailable"


def clean_accounts(status: Any) -> list[dict[str, Any]] | None:
    """The ``accounts`` of the report from ``hub status --json``, or ``None``
    for no field. Pure.

    An item with no good 12-hex id, an id seen before or a provider out of
    the list drops out. At most 8 items, and only the first live one stays
    live. A bad plan, use or time goes as null. ``usageError`` becomes one
    closed word. No other key of the hub leaves, so an address or a token
    of the hub never does."""
    items = status.get("accounts") if isinstance(status, dict) else None
    if not isinstance(items, list):
        return None
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if len(out) >= ACCOUNTS_MAX:
            break
        if not isinstance(item, dict):
            continue
        ident, provider, plan = item.get("id"), item.get("provider"), item.get("plan")
        if not isinstance(ident, str) or not _ACCOUNT_ID.fullmatch(ident) or ident in seen:
            continue
        if not isinstance(provider, str) or provider not in ACCOUNT_PROVIDERS:
            continue
        seen.add(ident)
        live = item.get("live") is True and not any(o["live"] for o in out)
        session, weekly = item.get("session"), item.get("weekly")
        out.append({
            "id": ident,
            "provider": provider,
            "plan": plan if isinstance(plan, str) and _ACCOUNT_PLAN.fullmatch(plan) else None,
            "live": live,
            "session_pct": _account_pct(session),
            "session_resets_at": _account_reset(session),
            "weekly_pct": _account_pct(weekly),
            "weekly_resets_at": _account_reset(weekly),
            "usage_error": _usage_word(item.get("usageError")),
        })
    # Review: the hub listed accounts and each one dropped out, so its format
    # is one this reporter does not know. Send no field, and the stored list
    # stays. An empty list would say "no account" on the record.
    if items and not out:
        return None
    return out


def read_hub_accounts(
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., Any] = subprocess.run,
) -> list[dict[str, Any]] | None:
    """The ``accounts`` of ``hub status --json``, by :func:`clean_accounts`.
    ``None`` when ``hub`` is not on the PATH, fails, times out or prints no
    JSON. The answer and the errors of the hub are never logged."""
    hub = which("hub")
    if not hub:
        return None
    try:
        done = run([hub, "status", "--json"], capture_output=True, check=False,
                   stdin=subprocess.DEVNULL, timeout=HUB_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if done.returncode != 0 or not isinstance(done.stdout, bytes):
        return None
    try:
        status = json.loads(done.stdout[:HUB_ANSWER_MAX_BYTES].decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None
    return clean_accounts(status)


#: A copy of agent_oauth.BOX_IDLE_KEYS (test_machine_health_report.py holds them equal).
IDLE_KEYS = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "UNKNOWN")
#: idle_work.py runs every 2 hours. An older run is stale.
IDLE_MAX_AGE_S = 9000
IDLE_REPORT_ENV = "MACHINE_IDLE_REPORT"


def idle_report_path(settings: Mapping[str, str], environ: Mapping[str, str] = os.environ) -> Path:
    """The idle report: ``MACHINE_IDLE_REPORT``, else ``~/lanes/idle-work.tsv``."""
    named = settings.get(IDLE_REPORT_ENV) or environ.get(IDLE_REPORT_ENV)
    return Path(named) if named else Path.home() / "lanes" / "idle-work.tsv"


def read_idle_counts(path: Path, now: float) -> dict[str, dict[str, int]] | None:
    """The ``idle_counts`` of the newest run in *path*, or ``None`` when the
    file is absent, damaged or stale. Counts only: no item leaves the box.
    The same rule as ``record_body`` in ``box_health.sh``."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - (1 << 20)))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    if size > (1 << 20):
        lines = lines[1:]
    rows = [ln.split("\t") for ln in lines if ln.count("\t") >= 3]
    if not rows:
        return None
    stamp = rows[-1][0]
    try:
        when = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc).timestamp()  # noqa: UP017 (old Python on a box)
    except ValueError:
        return None
    if not -300 <= now - when <= IDLE_MAX_AGE_S:
        return None
    counts = {k: {"did": 0, "would": 0} for k in IDLE_KEYS}
    for row in rows:
        if (row[0] == stamp and row[2] in counts and row[3] in ("did", "would")
                and len(row) > 4 and row[4] != "-"):
            counts[row[2]][row[3]] = min(counts[row[2]][row[3]] + 1, 1_000_000)
    return counts


def limit_state_path(settings: Mapping[str, str], environ: Mapping[str, str] = os.environ) -> Path:
    """The state file of the lane keeper: ``MACHINE_LIMIT_STATE`` of the env
    file or of the environment, else ``~/lanes/limit-state.json``."""
    named = settings.get(LIMIT_STATE_ENV) or environ.get(LIMIT_STATE_ENV)
    if named:
        return Path(named).expanduser()
    home = Path(environ.get("HOME") or environ.get("USERPROFILE") or str(Path.home()))
    return home / LIMIT_STATE_DEFAULT


def read_limits(path: Path, now: float) -> list[dict[str, Any]] | None:
    """The ``limits`` of *path*, by :func:`clean_limits`. A file that is
    absent or damaged gives ``None``, and so no field. A file that nests too
    deep for the parser (``RecursionError``) is damaged too."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None
    return clean_limits(state, now)


# ── The readings ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Proc:
    """One process that may be an agent session. It stays on the machine.
    ``exe`` is empty and ``argv`` is empty when the OS does not give them.
    ``argv`` holds the arguments one by one, so a flag is told apart from the
    same text inside a prompt."""

    name: str
    exe: str = ""
    argv: tuple[str, ...] = ()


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
    #: The processes that may be sessions, each a :class:`Proc` or a bare
    #: name. ``None`` means "no process list", and ``sessions`` is then null,
    #: never zero (§3.12.19 rule 3). Only the count of sessions leaves.
    processes: Sequence[Proc | str] | None = None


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


def is_session_name(name: Any) -> bool:
    """True when *name* is the name of the agent command line tool."""
    return isinstance(name, str) and name.strip().lower() in SESSION_NAMES


def is_session(proc: Proc | str) -> bool:
    """True when *proc* is an agent session. The Claude desktop app is not
    one: its install folder, its macOS name ``Claude`` and its Electron
    children (``--type=``) are left out."""
    if isinstance(proc, str):
        proc = Proc(name=proc)
    if not isinstance(proc, Proc) or not is_session_name(proc.name):
        return False
    if proc.name.strip() in DESKTOP_APP_NAMES:
        return False
    path = (proc.exe or "").replace("\\", "/").lower()
    if any(part in path for part in DESKTOP_APP_PATH_PARTS):
        return False
    # An argument that STARTS with ``--type=``. A prompt such as
    # ``claude -p "add a --type= flag"`` holds the text inside one argument,
    # and it is still a session.
    return not any(
        isinstance(arg, str) and arg.startswith(ELECTRON_CHILD_FLAG) for arg in proc.argv
    )


def count_sessions(processes: Sequence[Proc | str] | None) -> int | None:
    """The count of agent sessions, or ``None`` with no process list. Only
    this count leaves the machine."""
    if processes is None:
        return None
    return min(sum(1 for p in processes if is_session(p)), SESSIONS_MAX)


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
    reading: Reading,
    state: Mapping[str, Any],
    *,
    now: float,
    label: str,
    limits: list[dict[str, Any]] | None = None,
    idle_counts: dict[str, dict[str, int]] | None = None,
    accounts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """The arguments of ``report_box_health``: the ONE dict that leaves the
    machine. Pure: no I/O and no clock. Each value is a number in its server
    bound, a closed word, the label or the version. A value out of its bound
    goes as null, so one bad reading never fails the whole report.

    LIMIT-1b: *limits* of :func:`clean_limits` go as ``limits``, and an open
    limit sets ``quota_state`` to ``limited``. ``None`` adds no field.
    FLEET-3 (D4): a ``signed_out`` item does not set ``quota_state``. When
    its ``sign_in`` holds ``claude``, ``sign_in_state`` is ``signed_out``.
    FLEET-8: *accounts* of :func:`clean_accounts` go as ``accounts``."""
    word = reading.os_word if reading.os_word in OS_WORDS else None
    mem_free = _mb(reading.mem_free_bytes)
    cpu_pct = _cpu_pct(reading, state, now)
    window = _window(state, now)
    mems = [m for _, m, _ in window if m is not None] + ([mem_free] if mem_free is not None else [])
    cpus = [c for _, _, c in window if c is not None] + ([cpu_pct] if cpu_pct is not None else [])
    load = _finite(reading.load_1m)
    if word == "windows" or load is None or not 0 <= load <= LOAD_MAX:
        load = None
    payload: dict[str, Any] = {
        "mem_free_mb": mem_free,
        "disk_free_mb": _mb(reading.disk_free_bytes),
        "load_1m": None if load is None else round(load, 2),
        "sessions": count_sessions(reading.processes),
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
    if limits is not None:
        payload["limits"] = limits
        if any(item.get("kind") != LIMIT_SIGNED_OUT for item in limits):
            payload["quota_state"] = "limited"
        elif not limits:
            # MCAP-5b: a fresh limit file with no item reads ok. Only
            # signed_out items send no quota_state (FLEET-3, D4).
            payload["quota_state"] = "ok"
        if any(
            item.get("kind") == LIMIT_SIGNED_OUT and "claude" in (item.get("sign_in") or ())
            for item in limits
        ):
            payload["sign_in_state"] = "signed_out"
    if idle_counts is not None:
        payload["idle_counts"] = idle_counts
    if accounts is not None:
        payload["accounts"] = accounts
    return payload


def without_signed_out(payload: Mapping[str, Any]) -> dict[str, Any] | None:
    """FLEET-3 (D9). *payload* with no ``signed_out`` item in ``limits``, for
    the one second try. ``None`` when it holds no such item, so no second
    try goes. Pure."""
    limits = payload.get("limits")
    if not isinstance(limits, list):
        return None
    kept = [item for item in limits if item.get("kind") != LIMIT_SIGNED_OUT]
    if len(kept) == len(limits):
        return None
    return {**payload, "limits": kept}


def without_new_keys(payload: Mapping[str, Any]) -> dict[str, Any] | None:
    """FLEET-3 (D9) and FLEET-8. *payload* with no ``signed_out`` item and
    no ``accounts``, for the one second try. A server from before either
    slice refuses them. ``None`` when the payload holds neither, so no
    second try goes. Pure."""
    older = without_signed_out(payload) or dict(payload)
    older.pop("accounts", None)
    return None if older == dict(payload) else older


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
    processes: list[Proc] = []
    for proc in psutil.process_iter(["name"]):
        info = getattr(proc, "info", None) or {}
        name = str(info.get("name") or "")
        if not is_session_name(name):
            continue
        # Only for a process with the name of a session: its path and its
        # command line tell the desktop app apart. They stay here.
        processes.append(Proc(name=name, exe=_safe(proc.exe), argv=_safe_argv(proc.cmdline)))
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
        processes=processes,
    )


def _safe(read: Callable[[], Any]) -> str:
    """The value of *read* as text, or ``""`` when the OS refuses it (a
    process of another user, or one that ended)."""
    try:
        value = read()
    except Exception:
        return ""
    return "" if value is None else str(value)


def _safe_argv(read: Callable[[], Any]) -> tuple[str, ...]:
    """The arguments of a process one by one, as ``psutil`` gives them, or
    ``()`` when the OS refuses them. They stay on the machine."""
    try:
        value = read()
    except Exception:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(str(v) for v in value)
    return ()


def _proc_argv(entry: Path) -> tuple[str, ...]:
    """The arguments of a ``/proc/<pid>`` entry, split on NUL as the kernel
    stores them. They stay on the machine."""
    raw = (entry / "cmdline").read_bytes().rstrip(b"\x00")
    if not raw:
        return ()
    return tuple(part.decode("utf-8", "replace") for part in raw.split(b"\x00"))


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
    processes: list[Proc] = []
    for entry in root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            name = (entry / "comm").read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not is_session_name(name):
            continue
        processes.append(
            Proc(
                name=name,
                exe=_safe(functools.partial(os.readlink, entry / "exe")),
                argv=_safe_argv(functools.partial(_proc_argv, entry)),
            )
        )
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
        processes=processes,
    )


def read_from_stdlib(word: str, disk_path: str) -> Reading:
    """The few readings of the standard library, on Windows or macOS with no
    ``psutil``. Each other value goes as null. With no process list,
    ``processes`` stays ``None``, so ``sessions`` is null and never zero."""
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


#: The install command of ``psutil`` for each OS that needs it.
#: On macOS, launchd runs ``/usr/bin/python3`` (the plist), so the command
#: names that Python. A ``python3`` from python.org, Homebrew, pyenv or uv can
#: come first on PATH, and psutil would then go into another Python.
PSUTIL_INSTALL: dict[str, str] = {
    "windows": "py -3 -m pip install --user psutil",
    "macos": "/usr/bin/python3 -m pip install --user psutil",
}


def _load_psutil() -> Any:  # pragma: no cover - the real import
    """The ``psutil`` module, or ``None`` when it is not installed."""
    try:
        import psutil  # type: ignore[import-untyped]
    except ImportError:
        return None
    return psutil


def read_machine(
    word: str,
    *,
    load_psutil: Callable[[], Any] = _load_psutil,
    from_proc: Callable[..., Reading] = read_from_proc,
    from_stdlib: Callable[[str, str], Reading] = read_from_stdlib,
) -> Reading:
    """The readings of this machine. Linux reads ``/proc`` when ``psutil`` is
    not installed. Windows and macOS then have no memory, no CPU use and no
    sessions, so one WARNING line names the install command. The three
    readers are for a test."""
    disk = main_disk(word)
    psutil = load_psutil()
    if psutil is not None:
        return read_with_psutil(psutil, word, disk)
    if word == "linux":
        return from_proc(disk_path=disk)
    _say(
        logging.WARNING,
        "psutil is not installed, so the report holds no memory, no CPU use and"
        f" no sessions. Install it: {PSUTIL_INSTALL.get(word, 'pip install psutil')}",
    )
    return from_stdlib(word, disk)


# ── The state file ──────────────────────────────────────────────────────────


def load_state(path: Path) -> dict[str, Any]:
    """The state file, or an empty state when it is missing or broken."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path: Path, state: Mapping[str, Any]) -> None:
    """Write the state file whole. A new folder gets mode 700. The temp file
    has a unique name and mode 600 (``mkstemp``), and an atomic replace puts
    it in place, so two runs never write one temp file."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(state))
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temp)
        raise


# ── The transport (token rule 4) ────────────────────────────────────────────


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would take the bearer header to a second address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def build_opener(url: str) -> urllib.request.OpenerDirector:
    """The opener of the one POST.

    * :class:`_NoRedirect` refuses each redirect.
    * TLS checks the certificate and the host name (the default context).
    * A local ``http`` address (``localhost``, ``127.0.0.1`` or ``::1``) uses
      no proxy, so an ``http_proxy`` never reads the bearer in clear text.
      An ``https`` address keeps the proxy of the system. A proxy then sees
      only a TLS tunnel and the host name, and some networks allow no other
      way out."""
    handlers: list[urllib.request.BaseHandler] = [
        _NoRedirect(),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    ]
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host in _LOCAL_HOSTS:
        handlers.append(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers)


def _open(request: urllib.request.Request, timeout: float) -> Any:
    return build_opener(request.full_url).open(request, timeout=timeout)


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


#: The JSON-RPC code of invalid params: a schema refusal of the edge.
JSONRPC_INVALID_PARAMS = -32602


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
        failed = ReportRefused if code == JSONRPC_INVALID_PARAMS else SendFailed
        raise failed(f"Metorite refused the call (JSON-RPC error {code}).")
    result = message.get("result") or {}
    if result.get("isError"):
        # The answer is text of the server. Redact FIRST and cut after, so a
        # token that crosses the cut leaves no piece in the error text.
        texts = [
            _redact(str(p.get("text", "")))[:200]
            for p in result.get("content") or []
            if isinstance(p, dict)
        ]
        joined = " ".join(texts)
        refused = any(part in joined for part in PAYLOAD_REFUSALS)
        raise (ReportRefused if refused else SendFailed)(
            "Metorite refused the report: " + joined
        )
    content = result.get("structuredContent") or {}
    return str(content.get("reported_at") or "")


# ── The run ─────────────────────────────────────────────────────────────────


def _setup_logging(debug: bool, log_file: str | None = None) -> None:
    """One handler for the lines of this run: stderr, or *log_file*. Each
    line comes from :func:`_say`, so it is redacted already. ``pyw.exe`` of
    the Windows task has no console, so the task passes ``--log-file``. The
    file keeps at most :data:`LOG_FILE_MAX_BYTES` and one old copy."""
    for old in list(_LOG.handlers):
        _LOG.removeHandler(old)
        old.close()
    handler: logging.Handler
    if log_file:
        Path(log_file).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            log_file, maxBytes=LOG_FILE_MAX_BYTES, backupCount=1, encoding="utf-8"
        )
    else:
        handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(asctime)s machine-health: %(message)s"))
    _LOG.addHandler(handler)
    _LOG.setLevel(logging.DEBUG if debug else logging.INFO)


def _watchdog(deadline_s: float, exit_fn: Callable[[int], Any]) -> threading.Timer:
    """End the whole run after *deadline_s* seconds, with :data:`EXIT_FAILED`.
    A thread, not ``signal.alarm``: Windows has no alarm, and a DNS call in C
    does not always wake for a signal. ``os._exit`` ends the process even
    when the main thread waits in a call."""

    def expire() -> None:
        _say(logging.ERROR, f"The run passed its deadline of {deadline_s:g} s. The script stops.")
        for handler in _LOG.handlers:
            handler.flush()
        exit_fn(EXIT_FAILED)

    timer = threading.Timer(deadline_s, expire)
    timer.daemon = True
    timer.start()
    return timer


def _redacted_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return f"{parts.scheme}://{parts.hostname or ''}{parts.path}"


SENT_STAMP_NAME = "machine-health.sent"


def sent_stamp_path(state_file: Path) -> Path:
    """The sent-stamp lies beside the state file. box_health.sh reads its
    mtime to know that this script sends for the box (MCAP-5b)."""
    return state_file.parent / SENT_STAMP_NAME


def write_sent_stamp(state_file: Path, now: float) -> None:
    """The UTC time of an accepted send. No token and no payload."""
    try:
        path = sent_stamp_path(state_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        utc = datetime.timezone.utc  # noqa: UP017 (old Python on a box)
        stamp = datetime.datetime.fromtimestamp(now, utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        path.write_text(stamp + "\n", encoding="utf-8")
    except OSError:
        _say(logging.WARNING, "The sent-stamp could not be written.")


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
    host_reader: Callable[[], str | None] | None = None,
    hub_reader: Callable[[], list[dict[str, Any]] | None] = read_hub_accounts,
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
    label = choose_label(
        settings.get("MACHINE_LABEL"),
        reading.host_name,
        word,
        declared=(host_reader or read_machine_host)(),
    )
    limits = read_limits(limit_state_path(settings), now)
    try:
        idle = read_idle_counts(idle_report_path(settings), now)
    except Exception:
        _say(logging.WARNING, "The idle report could not be read. The report goes without idle_counts.")
        idle = None
    try:
        accounts = hub_reader()
    except Exception:
        _say(logging.WARNING, "The hub could not be read. The report goes without accounts.")
        accounts = None
    payload = collect(reading, state, now=now, label=label, limits=limits, idle_counts=idle,
                      accounts=accounts)
    if dry_run:
        print(json.dumps(rpc_body(payload)["params"]["arguments"], indent=2, sort_keys=True))
        return EXIT_OK
    next_state = remember(state, reading, payload, now=now)
    next_state["last_try"] = now
    save_state(state_file, next_state)
    _say(logging.DEBUG, f"POST {_redacted_url(url)} {json.dumps(rpc_body(payload))}")
    try:
        reported = sender(url, token, payload)
    except ReportRefused:
        # FLEET-3 (D9): a server from before FLEET-3 refuses the kind
        # signed_out, and one from before FLEET-8 refuses accounts. Send the
        # report once more without them, so the box still reports. Any other
        # refusal fails as before.
        older = without_new_keys(payload)
        if older is None:
            raise
        _say(logging.INFO, "Metorite refused a new value. The script sends once more without it.")
        reported = sender(url, token, older)
    # MCAP-5b: the stamp follows an accepted send only, so box_health.sh
    # skips its own send only while this reporter really reports.
    write_sent_stamp(state_file, now)
    _say(logging.INFO, f"Metorite stored the report at {reported or 'an unknown time'}.")
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    deadline_s: float = DEADLINE_S,
    exit_fn: Callable[[int], Any] = os._exit,
    **for_a_test: Any,
) -> int:
    """Parse *argv* and do one run within *deadline_s*. Each line goes
    through :func:`_say`, and no error leaves as a traceback. *exit_fn* and
    *for_a_test* (for :func:`run`) are for a test."""
    parser = argparse.ArgumentParser(
        description="Send the health of this machine to Metorite (MCAP-1). The env"
        f" file is {env_path(os_word())}."
    )
    parser.add_argument("--debug", action="store_true", help="Write more lines. Never the token.")
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Print the report and send nothing. No token is needed. An install"
        " step runs -n and checks that mem_total_mb, cpu_pct and sessions show.",
    )
    parser.add_argument(
        "--log-file",
        help="Write the lines to this file, not to stderr. Never the token.",
    )
    args = parser.parse_args(argv)
    _setup_logging(args.debug, args.log_file)
    timer = _watchdog(deadline_s, exit_fn)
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
    finally:
        timer.cancel()


if __name__ == "__main__":
    sys.exit(main())
