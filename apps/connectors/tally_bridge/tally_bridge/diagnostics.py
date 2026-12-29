"""LCJ-7a (task 5878): the diagnostics block for a support call.

``build_diagnostics`` makes ONE plain text block. The setup page, the
``diagnostics`` command and the setup route share it. It takes only plain
values from its caller. It never receives the link credential, a key or a
token, so none of them can reach the block.

A field with no real source in the code prints ``not known``. This module
does not probe for it. Only the log lines can hold a secret by accident, so
``redact_line`` scrubs each of them, and drops a line that still looks like a
secret after the scrub.

Only the loggers in ``ALLOWED_LOGGERS`` reach the block. A new logger must be
added there on purpose, after a check that it holds no books data.
"""

from __future__ import annotations

import collections
import logging
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, quote_plus

from tally_bridge.brand import product_name
from tally_bridge.settings import link_host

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

#: The ONLY loggers whose records the ring and the file tail may keep. Each one
#: logs link, setup, pipe, tray, update or service lifecycle text and holds no
#: books data. A name matches when it is equal to an entry or starts with the
#: entry and a dot. A new logger is NOT kept until a person adds it here on
#: purpose, after a check that it never logs data from the books.
ALLOWED_PREFIXES = (
    "tally_bridge.transport",  # transport/address.py
    "tally_bridge.link",  # transport/link/*.py and linkcli.py
    "tally_bridge.setup",  # setup/routes.py and setup/bc_routes.py
    "tally_bridge.setup_pipe",  # windows/setup_pipe.py
    "tally_bridge.windows",
    "tally_bridge.macos",
    "tally_bridge.tray",  # tray/*.py and __main__.py
    "tally_bridge.update",  # update/check.py
    "uvicorn.error",
)
#: Names that match only when equal, with no prefix match.
ALLOWED_EXACT = (
    "tally_bridge",  # __main__.py lifecycle messages
    "uvicorn",
)
ALLOWED_LOGGERS = ALLOWED_PREFIXES + ALLOWED_EXACT
#: The words of the line header: date, time, level, then the logger name.
_HEADER = re.compile(r"^\d{4}-\d\d-\d\d[ T][\d:,.]+\s+[A-Z]+\s+(\S+)\s")
#: A message is cut to this length before any pattern runs on it.
MAX_INPUT = 1000


def _is_allowed_logger(name: str) -> bool:
    return name in ALLOWED_EXACT or any(
        name == n or name.startswith(n + ".") for n in ALLOWED_PREFIXES
    )


_SECRET_WORDS = (
    r"token|secret|password|passwd|pwd|pass|pin|otp|apikey|api-key|credential|key|code"
    r"|authorization|cookie|auth|session|sig|pw"
)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[^\s\"',;]+")
_USERINFO = re.compile(r"(?i)(://)[^/\s@]+@")
#: Userinfo with no scheme, for example ``user:pass@10.0.0.1``.
_BARE_USERINFO = re.compile(r"[^\s/@:]+:[^\s/@]+@(?=[\w.\[-])")
_QUERY = re.compile(r"\?\S+")
_SEP = r"(?:%3[DdAa]|:=|[=:\uff1a])"
_PAIR = re.compile(
    r"(?i)([\w.-]{0,40}(?:" + _SECRET_WORDS + r")[\w.-]{0,40}[\"']?)(\s{0,5}" + _SEP + r"\s{0,5})"
    r"(\"[^\"]*\"|'[^']*'|[\[{][^\n]*|[^\n,;}]+)"
)
#: An Authorization header keeps no part of its value, scheme word included.
_AUTH_HEADER = re.compile(r"(?i)\bauthorization\s*[=:]\s*[^\n,;]+")
#: A password may hold spaces, so it takes the rest of the line.
_PASSWORD = re.compile(
    r"(?i)(\b(?:[\w.-]{0,40}[_.-]|(?-i:[a-z]{1,20}(?=P)))?(?:pass(?:word|wd)?|pwd)[\w.-]{0,20}\s*[=:]\s*)[^\n]*"
)
#: A secret word and its value with no ``=`` or ``:``, for example "setup key abc123".
_WORD_VALUE = re.compile(
    r"(?i)\b(setup[\s_-]?key|api[\s_-]?key|token|secret)\b(\s+(?:is\s+)?)(?!\[redacted\])\S*\d\S*"
)
#: A JWT of any length: its header always starts with ``eyJ``.
_JWT = re.compile(r"\beyJ[\w-]*\.[\w-]*\.[\w-]*")
_SHORT_K = re.compile(r"(?i)\bk\s*=\s*[^\s,;&}]+")
_ENCODED_K = re.compile(r"(?i)(?:\?|%3F|&|%26)k(?:=|%3D)\S*")
#: A user code after one of its words, in any letter case, with or without the dash.
_CODE_AFTER_WORD = re.compile(
    r"(?i)(\b(?:code|pair|pairing|user|device)\b[^\n]{0,30}?)(?<!\[)\b(?:[a-z0-9]{4}(?:[- ][a-z0-9]{4}\b)+|[a-z0-9]{8}\b)"
)
#: The shape of a call log line, and the words of a refused call. The books own that text.
_BOOKS_TEXT = re.compile(r"(?i)[\"\\]*inputs[\"\\]*\s*:|could not find|tally refused")
_USER_CODE = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4}\b")
_LONG = re.compile(r"[A-Za-z0-9_\-+/=]{20,}")
#: A line that still matches one of these after the scrub is dropped whole.
_SUSPICIOUS = re.compile(
    r"(?i)(\bbearer\s+(?!\[)|://[^/\s]*@|[?&]\w+=|\bk=|%3Fk%3D|[A-Za-z0-9_\-+/=]{32,}"
    r"|(?:" + _SECRET_WORDS + r")\w*[\"']?\s*[=:]\s*(?!\[redacted\])\S)"
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def _hide_pair(m: re.Match[str]) -> str:
    return f"{m.group(1)}{m.group(2)}{HIDDEN}"


def redact_line(line: str, company_names: Iterable[str] = ()) -> str:
    """One log line, with each secret kind removed, cut to 200 characters.
    The whole line becomes ``[line removed]`` when it still looks like a
    secret after the scrub."""
    text = _CONTROL.sub(" ", str(line)[: MAX_INPUT * 2]).strip()[:MAX_INPUT]
    if _BOOKS_TEXT.search(text):
        return REMOVED
    # A JSON line escapes the quote of a name. Undo that before the name match.
    text = text.replace('\\"', '"')
    for name in sorted({n.strip() for n in company_names if isinstance(n, str)}, key=len)[::-1]:
        if len(name) < 3:
            continue
        forms = {
            name,
            quote(name, safe=""),
            quote_plus(name),
            name.replace("'", "''"),
            quote(name.replace("'", "''"), safe=""),
        }
        for form in sorted(forms, key=len, reverse=True):
            text = re.sub(re.escape(form), COMPANY, text, flags=re.IGNORECASE)
    text = _USERINFO.sub(r"\1" + HIDDEN + "@", text)
    text = _BARE_USERINFO.sub(HIDDEN + "@", text)
    text = _BEARER.sub(lambda m: f"{m.group(1)} {HIDDEN}", text)
    text = _ENCODED_K.sub("?k=" + HIDDEN, text)
    text = _QUERY.sub("?" + HIDDEN, text)
    text = _AUTH_HEADER.sub("Authorization: " + HIDDEN, text)
    text = _PASSWORD.sub(lambda m: m.group(1) + HIDDEN, text)
    text = _JWT.sub(HIDDEN, text)
    text = _WORD_VALUE.sub(_hide_pair, text)
    text = _PAIR.sub(_hide_pair, text)
    text = _SHORT_K.sub("k=" + HIDDEN, text)
    text = _USER_CODE.sub(HIDDEN, text)
    text = _CODE_AFTER_WORD.sub(lambda m: m.group(1) + HIDDEN, text)
    text = _LONG.sub(HIDDEN, text)
    if _SUSPICIOUS.search(text):
        return REMOVED
    return text[:MAX_LINE]


def proxy_in_use(environ: Mapping[str, str]) -> bool:
    """True when a proxy variable is set, or the system names a proxy (on
    Windows, the Internet Settings registry key, which httpx also reads).
    It never returns a value."""
    import urllib.request

    system = {k: v for k, v in urllib.request.getproxies().items() if k != "no" and v}
    return proxy_variable_set(environ) or bool(system)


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
    link_note: str | None = None,
    link_url: str = "",
) -> str:
    """The block. A value of None prints ``not known``.

    *tally_release* is the release text, ``not reached`` or None.
    *link_mode* is the mode word only. *link_note* is a fixed text for the
    link line when the caller cannot know the mode. *proxy_set* says only whether a proxy
    setting exists. *clock_offset* is a text such as ``+2 s``, or None. Of
    *link_url* the block prints the host only."""
    names = list(company_names)
    lines = [redact_line(line, names) for line in log_lines if str(line).strip()]
    mode = link_mode if link_mode in LINK_MODES else None
    proxy = NOT_KNOWN if proxy_set is None else ("yes" if proxy_set else "no")
    out = [
        "Connector diagnostics",
        f"Connector version: {_field(version)}",
        f"TallyPrime release: {_field(tally_release)}",
        f"Link state: {_field(link_note) if link_note and not mode else _field(mode)}",
        f"Link host: {_field(link_host(link_url))}",
        f"Last poll or call: {last_call.isoformat(timespec='seconds') if last_call else NOT_KNOWN}",
        f"Proxy setting on this machine: {proxy}",
        f"Clock offset against {product_name()}: {_field(clock_offset)}",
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
        if not _is_allowed_logger(record.name):
            return
        try:
            when = datetime.fromtimestamp(record.created).isoformat(timespec="seconds")
            self.lines.append(
                f"{when} {record.levelname} {record.name} {record.getMessage()[: MAX_INPUT * 2]}"
            )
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
    kept: list[str] = []
    # Lines before the first header may be the tail of a cut record. Drop them.
    skip = True
    for line in data.decode("utf-8", errors="replace").splitlines():
        header = _HEADER.match(line)
        if header:
            skip = not _is_allowed_logger(header.group(1))
        # Keep header lines only. A traceback line can hold books text.
        if header and not skip:
            kept.append(line)
    return kept[-count:]
