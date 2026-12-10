"""LCJ-7a (task 5878): the diagnostics block for a support call.

``build_diagnostics`` makes ONE plain text block. The setup page, the
``diagnostics`` command and the setup route share it. It takes only plain
values from its caller. It never receives the link credential, a key or a
token, so none of them can reach the block.

A field with no real source in the code prints ``not known``. This module
does not probe for it. Only the log lines can hold a secret by accident, so
``redact_line`` scrubs each of them, and drops a line that still looks like a
secret after the scrub.
"""

from __future__ import annotations

import collections
import logging
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path

NOT_KNOWN = "not known"
NOT_REACHED = "not reached"
LOG_LINES = 20
MAX_LINE = 200
REMOVED = "[line removed]"
HIDDEN = "[redacted]"
COMPANY = "[company]"
#: The modes of the link that the block may print. Any other text prints as not known.
LINK_MODES = frozenset(
    {"off", "not_linked", "waiting_approval", "waiting_confirm", "linked", "disconnected"}
)
#: The names of the standard proxy variables. The block reads the names, never a value.
PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")

_SECRET_WORDS = r"token|secret|password|passwd|credential|key|code|authorization|cookie"
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[^\s\"',;]+")
_USERINFO = re.compile(r"(?i)(://)[^/\s@]+@")
_QUERY = re.compile(r"\?\S+")
_PAIR = re.compile(
    r"(?i)([\w.-]*(?:" + _SECRET_WORDS + r")[\w.-]*[\"']?)(\s*[=:]\s*)"
    r"(\"[^\"]*\"|'[^']*'|[^\s,;&}]+)"
)
_SHORT_K = re.compile(r"(?i)\bk\s*=\s*[^\s,;&}]+")
_USER_CODE = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b")
_LONG = re.compile(r"[A-Za-z0-9_\-+/=]{20,}")
#: A line that still matches one of these after the scrub is dropped whole.
_SUSPICIOUS = re.compile(
    r"(?i)(\bbearer\s+(?!\[)|://[^/\s]*@|[?&]\w+=|\bk=|[A-Za-z0-9_\-+/=]{32,}"
    r"|(?:" + _SECRET_WORDS + r")\w*[\"']?\s*[=:]\s*(?!\[redacted\])\S)"
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def _hide_pair(m: re.Match[str]) -> str:
    return f"{m.group(1)}{m.group(2)}{HIDDEN}"


def redact_line(line: str, company_names: Iterable[str] = ()) -> str:
    """One log line, with each secret kind removed, cut to 200 characters.
    The whole line becomes ``[line removed]`` when it still looks like a
    secret after the scrub."""
    text = _CONTROL.sub(" ", str(line)).strip()
    for name in sorted({n.strip() for n in company_names if isinstance(n, str)}, key=len)[::-1]:
        if len(name) >= 2:
            text = re.sub(re.escape(name), COMPANY, text, flags=re.IGNORECASE)
    text = _USERINFO.sub(r"\1" + HIDDEN + "@", text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} {HIDDEN}", text)
    text = _QUERY.sub("?" + HIDDEN, text)
    text = _PAIR.sub(_hide_pair, text)
    text = _SHORT_K.sub("k=" + HIDDEN, text)
    text = _USER_CODE.sub(HIDDEN, text)
    text = _LONG.sub(HIDDEN, text)
    if _SUSPICIOUS.search(text):
        return REMOVED
    return text[:MAX_LINE]


def proxy_variable_set(environ: Mapping[str, str]) -> bool:
    """True when a standard proxy variable is set. It never returns a value,
    because a proxy address can hold a password."""
    # Windows folds the case of names, so compare in upper case on every system.
    names = {name.upper() for name, value in environ.items() if value}
    return any(n.upper() in names for n in PROXY_VARIABLES)


def _field(value: str | None) -> str:
    return _CONTROL.sub(" ", value).strip()[:MAX_LINE] if value else NOT_KNOWN


def build_diagnostics(
    *,
    version: str,
    tally_release: str | None = None,
    link_mode: str | None = None,
    last_call: datetime | None = None,
    proxy_set: bool | None = None,
    clock_offset: str | None = None,
    log_lines: Iterable[str] = (),
    company_names: Iterable[str] = (),
) -> str:
    """The block. A value of None prints ``not known``.

    *tally_release* is the release text, ``not reached`` or None.
    *link_mode* is the mode word only. *proxy_set* says only whether a proxy
    setting exists. *clock_offset* is a text such as ``+2 s``, or None."""
    names = list(company_names)
    lines = [redact_line(line, names) for line in log_lines if str(line).strip()]
    mode = link_mode if link_mode in LINK_MODES else None
    proxy = NOT_KNOWN if proxy_set is None else ("yes" if proxy_set else "no")
    out = [
        "Connector diagnostics",
        f"Connector version: {_field(version)}",
        f"TallyPrime release: {_field(tally_release)}",
        f"Link state: {_field(mode)}",
        f"Last poll or call: {last_call.isoformat(timespec='seconds') if last_call else NOT_KNOWN}",
        f"Proxy setting on this machine: {proxy}",
        f"Clock offset against Metorite: {_field(clock_offset)}",
        f"Last {LOG_LINES} log lines:",
        *(lines[-LOG_LINES:] or ["(none)"]),
    ]
    return "\n".join(out) + "\n"


# --- The log lines -----------------------------------------------------------------


class RingHandler(logging.Handler):
    """Keeps the last lines of the log in memory, for the setup route. It
    keeps the message only, never the traceback."""

    def __init__(self, size: int = LOG_LINES) -> None:
        super().__init__(logging.INFO)
        self.lines: collections.deque[str] = collections.deque(maxlen=size)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            when = datetime.fromtimestamp(record.created).isoformat(timespec="seconds")
            self.lines.append(f"{when} {record.levelname} {record.name} {record.getMessage()}")
        except Exception:
            self.handleError(record)


_RING = RingHandler()


def install_ring() -> None:
    """Attach the ring to the root log once."""
    root = logging.getLogger()
    if _RING not in root.handlers:
        root.addHandler(_RING)


def ring_lines() -> list[str]:
    return list(_RING.lines)


def tail_lines(path: Path, count: int = LOG_LINES) -> list[str]:
    """The last *count* lines of a log file, or none when it cannot be read."""
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            handle.seek(max(0, handle.tell() - 65536))
            data = handle.read()
    except OSError:
        return []
    return data.decode("utf-8", errors="replace").splitlines()[-count:]
