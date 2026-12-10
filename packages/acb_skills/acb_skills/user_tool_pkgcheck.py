"""The host package check of a user tool (SBX-5b2, Metorite task 4293).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.6 decisions 7 and 19, and
``project-docs/specs/ai_studio.md`` §19.5. The persist step of SBX-5b3 calls
:func:`check_lock` before it stores a version. Until then, no production
module calls this module.

The check is pure. It reads no database, no Redis and no secret. It makes
HTTPS calls to two hosts only: ``pypi.org`` (the JSON API) and
``api.osv.dev``. The caller can give an ``httpx.AsyncClient``, so a test
uses ``httpx.MockTransport`` and never the network.

The rules, for each locked package:

* The name and the version must match a strict pattern before any call.
  This stops a URL injection.
* PyPI must answer 200 with JSON. The locked file is the entry of
  ``urls`` whose ``digests.sha256`` equals the locked hash. Its
  ``upload_time_iso_8601`` must be 14 days old or more. No matching file
  refuses.
* The licence comes from ``info.license_expression``, then from the
  ``License ::`` classifiers. The free text ``info.license`` is not read.
* OSV must answer 200 with JSON. An advisory with the label HIGH or
  CRITICAL, a CVSS score of 7.0 or more, or no severity refuses. A vector
  that this module cannot score refuses. A CVSS v4 vector is ignored when
  the advisory has another usable severity.

Each fault fails closed: a timeout, a transport error, a status that is not
200, bad JSON or a missing field refuses. An empty lock is ok, with no call.
A log line names the package and the reason code only, never a body.

**The resolve of a lock (task 5539).** :func:`resolve_lock` gives each
``name==version`` line of a build the SHA-256 of each wheel of that exact
release, before the install. It uses the same client, limits and hosts as
the check. It keeps the ``bdist_wheel`` files that are not yanked. A line
that holds a hash already keeps that hash only when PyPI lists it as such a
wheel, and else it refuses. A yanked release, a release with no wheel and
each fault refuse. In a build round it also applies the licence, age and
OSV rules of the check before the grant (task 5563 added OSV).
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

import httpx

log = logging.getLogger(__name__)

# ── The hosts and the limits ──────────────────────────────────────────────

#: The only two hosts that this module calls. ``test_user_tool_build.py``
#: holds the fence.
PYPI_HOST = "pypi.org"
OSV_HOST = "api.osv.dev"
OSV_QUERY_URL = f"https://{OSV_HOST}/v1/query"

#: The connect timeout and the total time of one call, in seconds.
CONNECT_TIMEOUT_S = 5.0
CALL_TIMEOUT_S = 10.0
#: The time of the whole check, in seconds.
CHECK_TIMEOUT_S = 30.0
#: The youngest version that the check accepts.
MIN_AGE = timedelta(days=14)
#: The most bytes of one answer. A larger answer refuses.
MAX_BODY_BYTES = 8 * 1024 * 1024
#: The most OSV pages for one package. One more page refuses.
MAX_OSV_PAGES = 5
#: The most calls in flight at one time.
MAX_PARALLEL = 4
#: The lowest CVSS score that refuses.
CVSS_REFUSE_AT = 7.0

#: A project name (PEP 508), and a version that starts with a digit and has
#: no local part. Both are stricter than the lock line of ``user_tool_build``.
_NAME_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?")
_VERSION_RE = re.compile(r"[0-9][A-Za-z0-9.!_-]{0,63}")
#: The locked hash: SHA-256, 64 lower-case hex digits, as the lock line has it.
_SHA256_RE = re.compile(r"[0-9a-f]{64}")

# ── The reason codes ──────────────────────────────────────────────────────

BAD_NAME = "bad_name"
BAD_VERSION = "bad_version"
BAD_HASH = "bad_hash"
HASH_UNKNOWN = "hash_unknown"
WRONG_HOST = "wrong_host"
INTERNAL = "internal"
DUPLICATE_NAME = "duplicate_name"
TIMEOUT = "timeout"
DEADLINE = "deadline"
HTTP_ERROR = "http_error"
HTTP_STATUS = "http_status"
TOO_LARGE = "too_large"
BAD_JSON = "bad_json"
BAD_FIELD = "bad_field"
YOUNG = "young"
NO_FILES = "no_files"
LICENCE_MISSING = "licence_missing"
LICENCE_OUTSIDE = "licence_outside"
ADVISORY_HIGH = "advisory_high"
ADVISORY_NO_SEVERITY = "advisory_no_severity"
ADVISORY_UNSCORED = "advisory_unscored"
OSV_PAGED = "osv_paged"
#: The codes of the resolve (task 5539).
YANKED = "yanked"
NO_WHEEL = "no_wheel"
TOO_MANY_WHEELS = "too_many_wheels"
#: Task 5563: OSV gave no usable answer for a line of a build round. It
#: stands for each OSV refusal that is not an advisory, so a fault of OSV
#: never reads as a fault of PyPI.
OSV_FAULT = "osv_fault"
#: The advisory codes of OSV. In a build round they refuse the line.
ADVISORY_CODES = frozenset({ADVISORY_HIGH, ADVISORY_NO_SEVERITY, ADVISORY_UNSCORED})

#: The most wheel hashes of one resolved line. A release with more wheels
#: refuses, so that a resolved lock stays inside the size of a package.
MAX_WHEELS = 200


@dataclass(frozen=True)
class Verdict:
    """The result of the check. ``ok`` is true, or ``reason`` and ``package``
    name the first refusal in the order of the lock names."""

    ok: bool
    reason: str | None = None
    package: str | None = None


OK = Verdict(ok=True)


class Pin(NamedTuple):
    """One lock line: the exact version and the SHA-256 of the locked file
    (``--hash=sha256:`` in ``user_tool_build._LOCK_LINE``). *more* holds
    each other hash of the line (task 5539). The age rule reads each one."""

    version: str
    sha256: str
    more: tuple[str, ...] = ()


class LockLine(NamedTuple):
    """One line of a lock for :func:`resolve_lock`. *hashes* is empty when
    the host must fill them."""

    name: str
    version: str
    hashes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Resolved:
    """The result of :func:`resolve_lock`. ``ok`` is true and ``lines`` holds
    each line with its hashes, or ``reason`` and ``package`` name the first
    refusal in the order of the lock."""

    ok: bool
    lines: tuple[LockLine, ...] = ()
    reason: str | None = None
    package: str | None = None

    def text(self) -> str:
        """The lock that pip reads: one line for each package, with one
        ``--hash=sha256:`` option for each hash. Empty for no line."""
        rows = [line.name + "==" + line.version
                + "".join(f" --hash=sha256:{h}" for h in line.hashes) for line in self.lines]
        return "".join(f"{row}\n" for row in rows)


class _Refused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ── The names ─────────────────────────────────────────────────────────────


def normalise_name(name: str) -> str:
    """The PEP 503 form of a project name."""
    return re.sub(r"[-_.]+", "-", name).lower()


# ── The licence ───────────────────────────────────────────────────────────

#: The SPDX ids of the allowed list of ``ai_studio.md`` §19.5, in lower case.
#: BSD is ``BSD-2-Clause`` or ``BSD-3-Clause``. ``0BSD`` and the other BSD
#: forms refuse, so the list stays closed. Apache is ``Apache-2.0``, and MPL is
#: ``MPL-2.0``. ``MIT-CMU``, the licence of Pillow, is on the list by the owner
#: decision of 2026-12-08 (task 5539). Its parent ``HPND`` and the other MIT
#: forms refuse. A ``+``, a ``WITH`` exception or a ``LicenseRef-`` refuses.
_ALLOWED_SPDX = frozenset({"mit", "mit-cmu", "apache-2.0", "isc", "mpl-2.0"})
_BSD_SPDX = re.compile(r"bsd-[23]-clause")
#: Task 5539: the allowed list as the build model reads it. The rule is
#: :func:`_check_licence`, and this text only names it.
ALLOWED_LICENCES_TEXT = "MIT, MIT-CMU, BSD-2-Clause, BSD-3-Clause, Apache-2.0, ISC or MPL-2.0"

#: The ``License ::`` classifiers of the allowed list. Any other one refuses.
_ALLOWED_CLASSIFIERS = frozenset({
    "License :: OSI Approved :: MIT License",
    "License :: OSI Approved :: CMU License (MIT-CMU)",
    "License :: OSI Approved :: BSD License",
    "License :: OSI Approved :: Apache Software License",
    "License :: OSI Approved :: ISC License (ISCL)",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)",
})

_SPDX_TOKEN = re.compile(r"\s*(\(|\)|[A-Za-z0-9.+:-]+)")


def _spdx_id_allowed(token: str) -> bool:
    low = token.lower()
    return low in _ALLOWED_SPDX or _BSD_SPDX.fullmatch(low) is not None


def _spdx_tokens(expression: str) -> list[str] | None:
    tokens: list[str] = []
    text = expression.strip()
    pos = 0
    while pos < len(text):
        m = _SPDX_TOKEN.match(text, pos)
        if m is None:
            return None
        tokens.append(m.group(1))
        pos = m.end()
    return tokens


class _SpdxParser:
    """A small parser of an SPDX expression. Each fault raises ``_Refused``."""

    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.at = 0

    def peek(self) -> str:
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def take(self) -> str:
        tok = self.peek()
        if not tok:
            raise _Refused(LICENCE_OUTSIDE)
        self.at += 1
        return tok

    def or_expr(self) -> bool:
        value = self.and_expr()
        while self.peek().upper() == "OR":
            self.take()
            right = self.and_expr()
            value = value or right
        return value

    def and_expr(self) -> bool:
        value = self.term()
        while self.peek().upper() == "AND":
            self.take()
            right = self.term()
            value = value and right
        return value

    def term(self) -> bool:
        tok = self.take()
        if tok == "(":
            value = self.or_expr()
            if self.take() != ")":
                raise _Refused(LICENCE_OUTSIDE)
            return value
        if tok == ")" or tok.upper() in {"AND", "OR", "WITH"}:
            raise _Refused(LICENCE_OUTSIDE)
        if self.peek().upper() == "WITH":
            raise _Refused(LICENCE_OUTSIDE)  # an exception is not on the list
        return _spdx_id_allowed(tok)


def spdx_allowed(expression: str) -> bool:
    """True when an SPDX expression permits a use under the allowed list.

    The choice (SBX-5b2): ``A AND B`` needs each term allowed, because the
    package holds both licences. ``A OR B`` needs one allowed term, because
    the user of the package can take that licence. AND binds before OR, as
    SPDX says. ``WITH``, an unknown id or a bad expression gives False.
    """
    tokens = _spdx_tokens(expression)
    if not tokens:
        return False
    parser = _SpdxParser(tokens)
    try:
        value = parser.or_expr()
    except _Refused:
        return False
    return value and parser.at == len(tokens)


def _check_licence(info: Mapping[str, Any]) -> None:
    expression = info.get("license_expression")
    if expression is not None and not isinstance(expression, str):
        raise _Refused(BAD_FIELD)
    if expression and expression.strip():
        if not spdx_allowed(expression):
            raise _Refused(LICENCE_OUTSIDE)
        return
    classifiers = info.get("classifiers")
    if classifiers is None:
        raise _Refused(LICENCE_MISSING)
    if not isinstance(classifiers, list) or not all(isinstance(c, str) for c in classifiers):
        raise _Refused(BAD_FIELD)
    licences = [c.strip() for c in classifiers if c.strip().startswith("License ::")]
    if not licences:
        raise _Refused(LICENCE_MISSING)
    # The choice (SBX-5b2): the classifiers do not say AND or OR. So each
    # licence classifier must be on the list. This fails closed.
    if any(c not in _ALLOWED_CLASSIFIERS for c in licences):
        raise _Refused(LICENCE_OUTSIDE)


# ── The age ───────────────────────────────────────────────────────────────


def _check_age(urls: Any, now: datetime, sha256: str) -> None:
    """The age of the locked file, matched by its SHA-256 (decision 19)."""
    if not isinstance(urls, list):
        raise _Refused(BAD_FIELD)
    if not urls:
        raise _Refused(NO_FILES)
    locked: dict[str, Any] | None = None
    for entry in urls:
        if not isinstance(entry, dict):
            raise _Refused(BAD_FIELD)
        digests = entry.get("digests")
        if isinstance(digests, dict) and digests.get("sha256") == sha256:
            locked = entry
            break
    if locked is None:
        raise _Refused(HASH_UNKNOWN)
    stamp = locked.get("upload_time_iso_8601")
    if not isinstance(stamp, str):
        raise _Refused(BAD_FIELD)
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError as exc:
        raise _Refused(BAD_FIELD) from exc
    if when.tzinfo is None:
        raise _Refused(BAD_FIELD)
    # A time in the future (a skewed clock) also gives an age below 14 days.
    if now - when < MIN_AGE:
        raise _Refused(YOUNG)


# ── CVSS ──────────────────────────────────────────────────────────────────

_V3_WEIGHTS: dict[str, dict[str, float]] = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2},
    "AC": {"L": 0.77, "H": 0.44},
    "PR": {"N": 0.85, "L": 0.62, "H": 0.27},
    "UI": {"N": 0.85, "R": 0.62},
    "S": {"U": 0.0, "C": 0.0},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}
_V3_PR_CHANGED = {"N": 0.85, "L": 0.68, "H": 0.5}

_V2_WEIGHTS: dict[str, dict[str, float]] = {
    "AV": {"L": 0.395, "A": 0.646, "N": 1.0},
    "AC": {"H": 0.35, "M": 0.61, "L": 0.71},
    "Au": {"M": 0.45, "S": 0.56, "N": 0.704},
    "C": {"N": 0.0, "P": 0.275, "C": 0.660},
    "I": {"N": 0.0, "P": 0.275, "C": 0.660},
    "A": {"N": 0.0, "P": 0.275, "C": 0.660},
}


def _metrics(parts: list[str]) -> dict[str, str] | None:
    out: dict[str, str] = {}
    for part in parts:
        key, sep, value = part.partition(":")
        if not sep or key in out:
            return None
        out[key] = value
    return out


def _roundup(value: float) -> float:
    """The Roundup function of CVSS v3.1, appendix A."""
    whole = round(value * 100_000)
    if whole % 10_000 == 0:
        return whole / 100_000.0
    return (math.floor(whole / 10_000) + 1) / 10.0


def cvss3_base_score(vector: str) -> float | None:
    """The base score of a CVSS v3.0 or v3.1 vector, or ``None`` when the
    vector is not a full, well-formed base vector. The temporal and the
    environmental metrics do not change the base score, so this ignores
    them."""
    parts = vector.strip().split("/")
    if not parts or parts[0] not in {"CVSS:3.0", "CVSS:3.1"}:
        return None
    metrics = _metrics(parts[1:])
    if metrics is None:
        return None
    base: dict[str, str] = {}
    for key, weights in _V3_WEIGHTS.items():
        value = metrics.get(key)
        if value not in weights:
            return None
        base[key] = value
    changed = base["S"] == "C"
    iss = 1 - ((1 - _V3_WEIGHTS["C"][base["C"]])
               * (1 - _V3_WEIGHTS["I"][base["I"]])
               * (1 - _V3_WEIGHTS["A"][base["A"]]))
    if changed:
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
        pr = _V3_PR_CHANGED[base["PR"]]
    else:
        impact = 6.42 * iss
        pr = _V3_WEIGHTS["PR"][base["PR"]]
    exploit = (8.22 * _V3_WEIGHTS["AV"][base["AV"]] * _V3_WEIGHTS["AC"][base["AC"]]
               * pr * _V3_WEIGHTS["UI"][base["UI"]])
    if impact <= 0:
        return 0.0
    if changed:
        return _roundup(min(1.08 * (impact + exploit), 10.0))
    return _roundup(min(impact + exploit, 10.0))


def cvss2_base_score(vector: str) -> float | None:
    """The base score of a CVSS v2 vector, or ``None`` when it is not a full,
    well-formed base vector. An optional ``(...)`` wrap or ``CVSS:2.0/``
    prefix is accepted."""
    text = vector.strip()
    if text.startswith("(") and text.endswith(")"):
        text = text[1:-1]
    parts = text.split("/")
    if parts and parts[0] == "CVSS:2.0":
        parts = parts[1:]
    metrics = _metrics(parts)
    if metrics is None:
        return None
    base: dict[str, float] = {}
    for key, weights in _V2_WEIGHTS.items():
        value = metrics.get(key)
        if value not in weights:
            return None
        base[key] = weights[value]
    impact = 10.41 * (1 - (1 - base["C"]) * (1 - base["I"]) * (1 - base["A"]))
    exploit = 20 * base["AV"] * base["AC"] * base["Au"]
    factor = 0.0 if impact == 0 else 1.176
    score = ((0.6 * impact) + (0.4 * exploit) - 1.5) * factor
    return math.floor(score * 10 + 0.5 + 1e-9) / 10.0


def _entry_score(entry: Any) -> float | None:
    """The score of one OSV ``severity`` entry, or ``None`` when this module
    cannot score it. CVSS v4 has no score here: its formula needs the
    macro-vector table, and the check fails closed on it."""
    if not isinstance(entry, dict):
        return None
    kind = entry.get("type")
    score = entry.get("score")
    if not isinstance(score, str):
        return None
    try:
        number = float(score)
    except ValueError:
        number = None
    if number is not None:
        return number if math.isfinite(number) and 0.0 <= number <= 10.0 else None
    if kind == "CVSS_V3":
        return cvss3_base_score(score)
    if kind == "CVSS_V2":
        return cvss2_base_score(score)
    return None


def _check_advisory(vuln: Any) -> None:
    if not isinstance(vuln, dict):
        raise _Refused(BAD_FIELD)
    label: str | None = None
    specific = vuln.get("database_specific")
    if isinstance(specific, dict):
        raw = specific.get("severity")
        if isinstance(raw, str) and raw.strip():
            label = raw.strip().upper()
    if label in {"HIGH", "CRITICAL"}:
        raise _Refused(ADVISORY_HIGH)
    if label is not None and label not in {"LOW", "MODERATE", "MEDIUM"}:
        raise _Refused(ADVISORY_UNSCORED)  # a label that this module does not know
    entries = vuln.get("severity")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise _Refused(BAD_FIELD)
    usable = label is not None
    unscored = False
    v4_only = False
    for entry in entries:
        score = _entry_score(entry)
        if score is not None:
            usable = True
            if score >= CVSS_REFUSE_AT:
                raise _Refused(ADVISORY_HIGH)
        elif isinstance(entry, dict) and entry.get("type") == "CVSS_V4":
            v4_only = True  # ignored when another severity is usable
        else:
            unscored = True
    if unscored or (v4_only and not usable):
        raise _Refused(ADVISORY_UNSCORED)
    if not usable:
        raise _Refused(ADVISORY_NO_SEVERITY)


# ── The calls ─────────────────────────────────────────────────────────────


async def _call(client: httpx.AsyncClient, method: str, host: str, url: str,
                body: dict[str, Any] | None = None) -> Any:
    """One call with its own total of 10 s. Returns the parsed JSON body.

    No redirect is followed, also when the caller's client follows them.
    An answer from another host refuses."""
    try:
        async with asyncio.timeout(CALL_TIMEOUT_S):
            async with client.stream(method, url, json=body,
                                     follow_redirects=False) as resp:
                # Advisory extra check: with follow_redirects=False the answer
                # always comes from the host of the request, so no test reaches it.
                if resp.url.host != host:
                    raise _Refused(WRONG_HOST)
                if resp.status_code != 200:
                    raise _Refused(HTTP_STATUS)
                chunks: list[bytes] = []
                size = 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BODY_BYTES:
                        raise _Refused(TOO_LARGE)
                    chunks.append(chunk)
    except TimeoutError as exc:
        raise _Refused(TIMEOUT) from exc
    except httpx.TimeoutException as exc:
        raise _Refused(TIMEOUT) from exc
    except httpx.HTTPError as exc:
        raise _Refused(HTTP_ERROR) from exc
    try:
        return json.loads(b"".join(chunks))
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise _Refused(BAD_JSON) from exc


async def _check_pypi(client: httpx.AsyncClient, name: str, pin: Pin,
                      now: datetime) -> None:
    data = await _call(client, "GET", PYPI_HOST,
                       f"https://{PYPI_HOST}/pypi/{name}/{pin.version}/json")
    if not isinstance(data, dict):
        raise _Refused(BAD_FIELD)
    info = data.get("info")
    if not isinstance(info, dict) or "urls" not in data:
        raise _Refused(BAD_FIELD)
    # Task 5539: a resolved line holds the hash of each wheel. pip can take
    # any of them, so each one must pass the age rule.
    for sha256 in (pin.sha256, *pin.more):
        _check_age(data["urls"], now, sha256)
    _check_licence(info)


async def _check_osv(client: httpx.AsyncClient, name: str, version: str) -> None:
    token: str | None = None
    for _page in range(MAX_OSV_PAGES):
        body: dict[str, Any] = {
            "package": {"name": name, "ecosystem": "PyPI"},
            "version": version,
        }
        if token is not None:
            body["page_token"] = token
        data = await _call(client, "POST", OSV_HOST, OSV_QUERY_URL, body)
        if not isinstance(data, dict):
            raise _Refused(BAD_FIELD)
        vulns = data.get("vulns", [])
        if not isinstance(vulns, list):
            raise _Refused(BAD_FIELD)
        for vuln in vulns:
            _check_advisory(vuln)
        nxt = data.get("next_page_token")
        if nxt is None or nxt == "":
            return
        if not isinstance(nxt, str):
            raise _Refused(BAD_FIELD)
        token = nxt
    raise _Refused(OSV_PAGED)


async def _check_one(client: httpx.AsyncClient, gate: asyncio.Semaphore,
                     name: str, pin: Pin, now: datetime,
                     done: dict[str, str | None]) -> None:
    async with gate:
        try:
            await _check_pypi(client, name, pin, now)
            await _check_osv(client, name, pin.version)
        except _Refused as refused:
            done[name] = refused.reason
            return
        except Exception as exc:
            # Each fault refuses (fail closed). CancelledError is a BaseException, so the deadline still ends
            # the task. The log names the exception class only, with no body and no trace.
            log.info("user tool package check fault package=%r error=%s", name[:100], type(exc).__name__)
            done[name] = INTERNAL
            return
    done[name] = None


def _refuse(reason: str, package: str) -> Verdict:
    log.info("user tool package check refused package=%r reason=%s", package[:100], reason)
    return Verdict(ok=False, reason=reason, package=package[:100])


def _own_client() -> httpx.AsyncClient:
    """The client of a check or a resolve with no client of the caller: the
    timeouts of decision 19, no redirect and no proxy from the environment."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(CALL_TIMEOUT_S, connect=CONNECT_TIMEOUT_S),
        follow_redirects=False,
        trust_env=False,
    )


def _validated(lock: Mapping[str, tuple[str, str]]) -> list[tuple[str, Pin]] | Verdict:
    """The lock as (normalised name, pin) pairs in name order, or the
    refusal of the first bad entry. No call runs before this passes."""
    pairs: dict[str, Pin] = {}
    for raw_name in sorted(lock, key=str):
        entry = lock[raw_name]
        if not isinstance(raw_name, str) or _NAME_RE.fullmatch(raw_name) is None:
            return _refuse(BAD_NAME, str(raw_name))
        name = normalise_name(raw_name)
        if not isinstance(entry, tuple) or len(entry) not in (2, 3):
            return _refuse(BAD_VERSION, name)
        version, sha256 = entry[0], entry[1]
        more = entry[2] if len(entry) == 3 else ()
        if not isinstance(version, str) or _VERSION_RE.fullmatch(version) is None:
            return _refuse(BAD_VERSION, name)
        if not isinstance(more, tuple) or not all(
                isinstance(h, str) and _SHA256_RE.fullmatch(h) for h in (sha256, *more)):
            return _refuse(BAD_HASH, name)
        if name in pairs:
            return _refuse(DUPLICATE_NAME, name)
        pairs[name] = Pin(version, sha256, more)
    return sorted(pairs.items())


async def check_lock(lock: Mapping[str, tuple[str, str]], *,
                     client: httpx.AsyncClient | None = None,
                     now: datetime | None = None) -> Verdict:
    """Check each package of *lock* against PyPI and OSV. *lock* maps a
    name to a :class:`Pin` (or a tuple): the version and the SHA-256 of
    the locked file.

    *client* is for a test (``httpx.MockTransport``). With no client, the
    check opens one with the timeouts of decision 19, no redirect and no
    proxy from the environment, and closes it. *now* is the clock of the
    age rule, in UTC by default. A *now* with no time zone raises
    ``ValueError`` before any call, because it is a fault of the caller.

    Returns :data:`OK`, or the refusal of the first package in name order.
    """
    if now is not None and now.utcoffset() is None:
        raise ValueError("check_lock needs a now with a time zone")
    pairs = _validated(lock)
    if isinstance(pairs, Verdict):
        return pairs
    if not pairs:
        return OK
    clock = now if now is not None else datetime.now(UTC)
    own = client is None
    http = client or _own_client()
    gate = asyncio.Semaphore(MAX_PARALLEL)
    done: dict[str, str | None] = {}
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_S):
            # The task group cancels and awaits each task before it exits,
            # so no task outlives the client.
            async with asyncio.TaskGroup() as group:
                for name, pin in pairs:
                    group.create_task(_check_one(http, gate, name, pin, clock, done))
    except TimeoutError:
        # The deadline names the first package in name order that had no
        # verdict yet.
        late = next((name for name, _pin in pairs if name not in done), pairs[0][0])
        return _refuse(DEADLINE, late)
    finally:
        if own:
            await http.aclose()
    for name, _pin in pairs:
        reason = done[name]
        if reason is not None:
            return _refuse(reason, name)
    return OK


# ── The resolve of a lock (task 5539) ─────────────────────────────────────


def _wheel_hashes(data: Any) -> list[str]:
    """The SHA-256 of each wheel of one release that is not yanked, in order
    of the hash. A yanked release, a release with no such wheel, or a bad
    field refuses."""
    if not isinstance(data, dict):
        raise _Refused(BAD_FIELD)
    info, urls = data.get("info"), data.get("urls")
    if not isinstance(info, dict) or not isinstance(urls, list):
        raise _Refused(BAD_FIELD)
    if info.get("yanked") is True:
        raise _Refused(YANKED)
    found: set[str] = set()
    for entry in urls:
        if not isinstance(entry, dict):
            raise _Refused(BAD_FIELD)
        if entry.get("packagetype") != "bdist_wheel" or entry.get("yanked") is True:
            continue
        digests = entry.get("digests")
        sha256 = digests.get("sha256") if isinstance(digests, dict) else None
        if not isinstance(sha256, str) or _SHA256_RE.fullmatch(sha256) is None:
            raise _Refused(BAD_FIELD)
        found.add(sha256)
    if not found:
        raise _Refused(NO_WHEEL)
    return sorted(found)


def _old_enough(urls: Any, now: datetime, sha256: str) -> bool:
    """True when the file of *sha256* passes the age rule of
    :func:`_check_age`. Only :data:`YOUNG` gives False. Each other refusal
    of that rule raises, so a bad field still fails closed."""
    try:
        _check_age(urls, now, sha256)
    except _Refused as refused:
        if refused.reason == YOUNG:
            return False
        raise
    return True


async def _resolve_one(client: httpx.AsyncClient, gate: asyncio.Semaphore, line: LockLine,
                       done: dict[str, LockLine | str], now: datetime | None) -> None:
    """Resolve one line into *done*, as a :class:`LockLine` or a reason code.
    The key is the normalised name. With *now* (the rules of a build round),
    the release must pass :func:`_check_licence`, the line keeps only the
    wheels that pass the age rule at *now*, and OSV must list no advisory
    that refuses (task 5563)."""
    key = normalise_name(line.name)
    async with gate:
        try:
            data = await _call(client, "GET", PYPI_HOST,
                               f"https://{PYPI_HOST}/pypi/{line.name}/{line.version}/json")
            wheels = _wheel_hashes(data)
            if now is not None:
                # The same licence rule as the persist check, on the same
                # JSON answer, so a build never installs a package that the
                # persist refuses for its licence.
                _check_licence(data["info"])
            if line.hashes:
                # A hash of the line must be a wheel of this release that
                # PyPI lists. The line keeps its own hashes only.
                if any(h not in wheels for h in line.hashes):
                    raise _Refused(HASH_UNKNOWN)
                kept = tuple(dict.fromkeys(line.hashes))
            else:
                if len(wheels) > MAX_WHEELS:
                    raise _Refused(TOO_MANY_WHEELS)
                kept = tuple(wheels)
            if now is not None:
                # The age rule of the persist check. A young wheel stays out
                # of the lock, so the stored set passes that check.
                kept = tuple(h for h in kept if _old_enough(data["urls"], now, h))
                if not kept:
                    raise _Refused(YOUNG)
                # Task 5563: the OSV rule of the persist check, before the
                # grant. An advisory keeps its code. Each other OSV refusal
                # is OSV_FAULT. The name is normalised, as in check_lock.
                try:
                    await _check_osv(client, key, line.version)
                except _Refused as refused:
                    if refused.reason in ADVISORY_CODES:
                        raise
                    raise _Refused(OSV_FAULT) from refused
            done[key] = LockLine(line.name, line.version, kept)
        except _Refused as refused:
            done[key] = refused.reason
        except Exception as exc:
            # Each fault refuses (fail closed). The log names the exception
            # class only, with no body and no trace.
            log.info("user tool lock resolve fault package=%r error=%s", line.name[:100],
                     type(exc).__name__)
            done[key] = INTERNAL


def _resolve_refused(reason: str, package: str) -> Resolved:
    log.info("user tool lock resolve refused package=%r reason=%s", package[:100], reason)
    return Resolved(ok=False, reason=reason, package=package[:100])


async def resolve_lock(lines: Sequence[LockLine], *,
                       client: httpx.AsyncClient | None = None,
                       rules: bool = False,
                       now: datetime | None = None) -> Resolved:
    """Give each line of *lines* the SHA-256 of each wheel of its release on
    PyPI (task 5539). The install of a user tool calls it before the grant.

    Each name and version must match the strict patterns before any call,
    and a name may be in the lock once. Each line asks the JSON API of PyPI
    for that name and version once, with the client, the timeouts and the
    deadline of :func:`check_lock`. A line with no hash
    gets every wheel hash of that release that is not yanked. A line with a
    hash keeps it only when PyPI lists it as such a wheel. A yanked release,
    a release with no wheel, a release with more than :data:`MAX_WHEELS`
    wheels and each fault refuse.

    *rules* is true for a build round. Then each release must also pass the
    licence rule of :func:`check_lock` (:data:`LICENCE_OUTSIDE`,
    :data:`LICENCE_MISSING`), and each line keeps only the wheels that pass
    its age rule. A line with no such wheel refuses :data:`YOUNG`. Then the
    line asks OSV with the advisory rule of :func:`check_lock` (task 5563).
    An advisory refuses with its own code. Each other OSV refusal refuses
    :data:`OSV_FAULT`. A stored run passes False, so a wheel that PyPI adds
    later changes nothing, and it asks no OSV.
    *now* is the clock of the age rule, in UTC by default. A *now* with no
    time zone raises ``ValueError`` before any call.

    Returns :class:`Resolved` with the lines in the order of the lock, or
    the refusal of the first line in that order.
    """
    if now is not None and now.utcoffset() is None:
        raise ValueError("resolve_lock needs a now with a time zone")
    clock = (now if now is not None else datetime.now(UTC)) if rules else None
    seen: set[str] = set()
    checked: list[LockLine] = []
    for line in lines:
        name, version, hashes = line
        if not isinstance(name, str) or _NAME_RE.fullmatch(name) is None:
            return _resolve_refused(BAD_NAME, str(name))
        if not isinstance(version, str) or _VERSION_RE.fullmatch(version) is None:
            return _resolve_refused(BAD_VERSION, name)
        if not isinstance(hashes, tuple) or not all(
                isinstance(h, str) and _SHA256_RE.fullmatch(h) for h in hashes):
            return _resolve_refused(BAD_HASH, name)
        if normalise_name(name) in seen:
            return _resolve_refused(DUPLICATE_NAME, name)
        seen.add(normalise_name(name))
        checked.append(LockLine(name, version, hashes))
    if not checked:
        return Resolved(ok=True)
    own = client is None
    http = client or _own_client()
    gate = asyncio.Semaphore(MAX_PARALLEL)
    done: dict[str, LockLine | str] = {}
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_S):
            async with asyncio.TaskGroup() as group:
                for line in checked:
                    group.create_task(_resolve_one(http, gate, line, done, clock))
    except TimeoutError:
        late = next((ln.name for ln in checked if normalise_name(ln.name) not in done),
                    checked[0].name)
        return _resolve_refused(DEADLINE, late)
    finally:
        if own:
            await http.aclose()
    out: list[LockLine] = []
    for line in checked:
        got = done[normalise_name(line.name)]
        if isinstance(got, str):
            return _resolve_refused(got, line.name)
        out.append(got)
    return Resolved(ok=True, lines=tuple(out))
