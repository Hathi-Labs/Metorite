"""CSY-12 (task 5300): the health of each MCP server of an org, and its breaker.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 and §3.7. One hash
for each org and server, in Redis, through ``acb_common.tenant_redis`` (R5),
beside the CSY-8 counter (``acb_common.mcp_use``). No migration. The key holds
a server name. A value holds a time, a count and a reason from a closed list. It
never holds a message, a URL, a header or a member.

Keys (each one starts with ``cc:<org>:``):

* ``mcp-health:<server>``: a hash. ``ok_at`` (the last answer), ``fail_at``
  (the last failed turn), ``reason`` (its code, :data:`REASONS`), ``fails``
  (failed turns in a row), ``down_at`` (the first failed turn of the row),
  ``open_at`` (the breaker opened or a probe failed) and ``noted`` (the claim
  of the one bell note of this outage).
* ``mcp-health-notes``: a hash of the org. One field for each server whose
  note is open. The bell reads it (``gateway.routes.shell.needs``).
* ``mcp-health-probe:<server>``: the lock of the one probe in
  :data:`OPEN_S` seconds, ``SET NX EX``.

**The rules.**

1. A failed turn adds one to ``fails``. A row of failed turns counts only
   within :data:`STREAK_WINDOW_S` of its first turn. An older row starts again
   at one.
2. At :data:`FAILS_TO_OPEN` failed turns in a row, the breaker opens. A turn
   then skips the connect for :data:`OPEN_S` seconds (:func:`gate`).
3. After :data:`OPEN_S` seconds, ONE turn tries the server, under the normal
   budget. The lock ``mcp-health-probe`` makes it one turn in all processes.
   A failed probe opens the breaker again. A good one closes it.
4. The breaker opens once per outage with ONE note. ``HINCRBY noted`` is
   atomic, so only the process that reads 1 writes the note.
5. Each answer (:func:`answered`) closes the breaker, clears the row and the
   note, and so re-arms the note for the next outage.

A Redis fault never fails a turn. :func:`gate` then lets each server connect,
as with the flag off. Each write logs the class of the fault and nothing else.

The flag ``MCP_SERVER_HEALTH_ORGS`` gates every write and every read here.
:func:`health_org_allowed` is its one reader. With it off, nothing reads or
writes Redis. Fence: ``tests/unit/test_mcp_server_health.py``.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from acb_common._log import get_logger
from acb_common.tenant_redis import TenantKey, get_tenant_redis, organization_scope

_log = get_logger("acb_common.mcp_health")

NAMESPACE = "mcp-health"
NOTES_NAMESPACE = "mcp-health-notes"
PROBE_NAMESPACE = "mcp-health-probe"
#: The failed turns in a row that open the breaker.
FAILS_TO_OPEN = 3
#: The row of failed turns counts only within this time of its first turn.
STREAK_WINDOW_S = 15 * 60
#: How long an open breaker skips the connect, and the time between probes.
OPEN_S = 120
#: The lock of one probe lives as long as the breaker stays open, so a probe
#: that dies with its process frees the next probe at the next window.
PROBE_LOCK_S = OPEN_S
#: The TTL of each key, as the CSY-8 counter has. An outage that lasts longer
#: starts a new note.
TTL_SECONDS = 8 * 24 * 3600
#: A Redis step that does not answer in this time ends. The turn goes on.
DEADLINE_S = 1.0
#: The closed list of the reason of a failed turn.
REASONS = ("timeout", "connect_failed", "server_error", "no_answer")

# The registry's own name rule (``gateway.connections.mcp.NAME_RE``), as CSY-8.
_SERVER_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,49}$")


def _client() -> Any:
    """The tenant client. A test replaces this one function."""
    return get_tenant_redis()


def _now() -> int:
    """The epoch seconds. A test replaces this one function."""
    return int(time.time())


def health_org_allowed(organization_id: object) -> bool:
    """True when ``MCP_SERVER_HEALTH_ORGS`` holds *organization_id*, or ``*``.

    The ONE reader of the flag. No org is false. It reads the settings on each
    call, so a SIGHUP reload applies a change. The org comes from the run or
    the session, never from request input (R5)."""
    from acb_common.settings import get_settings

    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "mcp_server_health_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def reason_code(raw: str) -> str:
    """The closed code of a short reason of the connect (``_maf_mcp._reason``)."""
    text = str(raw or "")
    low = text.lower()
    if "timeout" in low or low == "timed_out":
        return "timeout"
    if low.startswith("http_5"):
        return "server_error"
    if "connect" in low or low in ("oserror", "remoteprotocolerror", "readerror"):
        return "connect_failed"
    return "no_answer"


def _fault(op: str, exc: BaseException) -> None:
    """The class of the fault only. A message can echo a value."""
    _log.warning("mcp_health.fault", op=op, error=type(exc).__name__)


def _key(org: str, server: str) -> TenantKey:
    return TenantKey(org, NAMESPACE, (server,))


def _notes_key(org: str) -> TenantKey:
    return TenantKey(org, NOTES_NAMESPACE, ())


def _probe_key(org: str, server: str) -> TenantKey:
    return TenantKey(org, PROBE_NAMESPACE, (server,))


def _int(raw: Any) -> int:
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0


def _ok_name(org: str, server: str) -> bool:
    return bool(org) and bool(_SERVER_RE.match(server or ""))


@dataclass(frozen=True)
class Gate:
    """What a turn does with one server. ``closed`` connects as before.
    ``open`` skips the connect. ``probe`` connects once, as the one probe of
    the window. ``since`` is the first failed turn of the outage."""

    state: str
    since: int | None = None


CLOSED = Gate("closed")


async def _gate_one(org: str, server: str, now: int) -> Gate:
    r = _client()
    raw = await r.hgetall(_key(org, server)) or {}
    open_at = _int(raw.get("open_at"))
    if not open_at or _int(raw.get("fails")) < FAILS_TO_OPEN:
        return CLOSED
    since = _int(raw.get("down_at")) or open_at
    if now - open_at < OPEN_S:
        return Gate("open", since)
    claimed = await r.set(_probe_key(org, server), str(now), nx=True, ex=PROBE_LOCK_S)
    return Gate("probe", since) if claimed else Gate("open", since)


async def gate(org: str, servers: Iterable[str], *, now: int | None = None) -> dict[str, Gate]:
    """The :class:`Gate` of each server of *servers* in *org*, for one turn.

    A fault, a bad name or the flag off gives ``closed``: the server connects,
    as on main. It never raises but a cancel."""
    names = [str(s) for s in servers]
    out = dict.fromkeys(names, CLOSED)
    if not health_org_allowed(org):
        return out
    at = _now() if now is None else now
    wanted = [n for n in names if _ok_name(org, n)]
    try:
        with organization_scope(org):
            found = await asyncio.wait_for(
                asyncio.gather(*(_gate_one(org, n, at) for n in wanted)), DEADLINE_S)
        out.update(zip(wanted, found, strict=True))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _fault("gate", exc)
    return out


async def _fail_one(org: str, server: str, code: str, now: int) -> bool:
    """One failed turn of *server*. True when this call claimed the note."""
    r = _client()
    k = _key(org, server)
    n = _int(await r.hincrby(k, "fails", 1))
    raw = await r.hgetall(k) or {}
    open_at = _int(raw.get("open_at"))
    down_at = _int(raw.get("down_at"))
    fields: dict[str, Any] = {"fail_at": now, "reason": code}
    if open_at:
        # A probe failed, or a turn that started before the breaker opened.
        fields["open_at"] = now
    elif n <= 1 or not down_at or now - down_at > STREAK_WINDOW_S:
        # Rule 1: a new row of failed turns.
        if n != 1:
            fields["fails"] = 1
            n = 1
        fields["down_at"] = now
        down_at = now
    if not open_at and n >= FAILS_TO_OPEN:
        fields["open_at"] = now
        open_at = now
    await r.hset(k, mapping=fields)
    await r.expire(k, TTL_SECONDS)
    if not open_at:
        return False
    # Rule 4: one note for each outage, in all processes.
    if _int(await r.hincrby(k, "noted", 1)) != 1:
        return False
    note = json.dumps({"at": now, "since": down_at or now, "reason": code}, sort_keys=True)
    await r.hset(_notes_key(org), server, note)
    await r.expire(_notes_key(org), TTL_SECONDS)
    return True


async def _answer_one(org: str, server: str, now: int) -> None:
    """One answer of *server*: rule 5, in one round trip."""
    r = _client()
    k = _key(org, server)
    pipe = r.pipeline()
    pipe.hset(k, mapping={"ok_at": now, "fails": 0})
    pipe.expire(k, TTL_SECONDS)
    pipe.delete(_probe_key(org, server))
    await pipe.execute()
    await r.hdel(k, "open_at", "down_at", "noted")
    await r.hdel(_notes_key(org), server)


async def record(org: str, outcomes: Mapping[str, str | None], *,
                 now: int | None = None) -> list[str]:
    """Write the outcome of each server of one turn.

    *outcomes* maps a server name to None for a server that answered, or to
    a code of :data:`REASONS` for a failed turn. A server that the turn did
    not contact is not in it. Returns the servers whose note this call
    claimed. It never raises but a cancel."""
    if not outcomes or not health_org_allowed(org):
        return []
    at = _now() if now is None else now
    noted: list[str] = []

    async def _one(server: str, code: str | None) -> None:
        if code is None:
            await _answer_one(org, server, at)
        elif await _fail_one(org, server, code if code in REASONS else "no_answer", at):
            noted.append(server)

    wanted = [(s, c) for s, c in outcomes.items() if _ok_name(org, s)]
    try:
        with organization_scope(org):
            await asyncio.wait_for(
                asyncio.gather(*(_one(s, c) for s, c in wanted)), DEADLINE_S * 2)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _fault("record", exc)
    for server in noted:
        _log.warning("mcp.server_down_noted", name=server)
    return sorted(noted)


async def answered(org: str, server: str, *, now: int | None = None) -> bool:
    """One answer of *server* outside a turn's connect: a good call or a
    console Test. True when it wrote. It never raises but a cancel."""
    if not health_org_allowed(org) or not _ok_name(org, server):
        return False
    at = _now() if now is None else now
    try:
        with organization_scope(org):
            await asyncio.wait_for(_answer_one(org, server, at), DEADLINE_S)
        return True
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _fault("answered", exc)
        return False


def _view(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """The console view of one hash, or None when no turn wrote it."""
    ok_at = _int(raw.get("ok_at")) or None
    fail_at = _int(raw.get("fail_at")) or None
    fails = _int(raw.get("fails"))
    if ok_at is None and fail_at is None:
        return None
    down = fails > 0 and fail_at is not None and (ok_at is None or fail_at >= ok_at)
    reason = str(raw.get("reason") or "")
    return {
        "state": "down" if down else "up",
        "since": (_int(raw.get("down_at")) or fail_at) if down else None,
        "reason": (reason if reason in REASONS else "no_answer") if down else None,
        "last_ok_at": ok_at,
        "fails_in_row": fails if down else 0,
        "breaker_open": bool(down and _int(raw.get("open_at")) and fails >= FAILS_TO_OPEN),
    }


async def read_health(org: str, servers: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The console view of each server of *servers* that a turn reached.

    A server with no record, a fault or the flag off gives no entry. The
    caller checked that each server is a server of *org*. It never raises
    but a cancel."""
    names = [str(s) for s in servers if _ok_name(org, str(s))]
    if not names or not health_org_allowed(org):
        return {}
    try:
        with organization_scope(org):
            r = _client()
            raws = await asyncio.wait_for(
                asyncio.gather(*(r.hgetall(_key(org, n)) for n in names)), DEADLINE_S)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _fault("read_health", exc)
        return {}
    out: dict[str, dict[str, Any]] = {}
    for name, raw in zip(names, raws, strict=True):
        view = _view(raw or {})
        if view is not None:
            out[name] = view
    return out


@dataclass(frozen=True)
class Note:
    """One open bell note: the server, when the note was written, the first
    failed turn of the outage, and the reason code."""

    server: str
    at: int
    since: int
    reason: str


async def open_notes(org: str) -> list[Note]:
    """The open notes of *org*, the newest first. Raises on a fault, so the
    bell source reads ``failed`` and never a false empty."""
    if not health_org_allowed(org):
        return []
    with organization_scope(org):
        raw = await asyncio.wait_for(_client().hgetall(_notes_key(org)), DEADLINE_S) or {}
    out: list[Note] = []
    for server, value in raw.items():
        name = server.decode() if isinstance(server, bytes) else str(server)
        if not _SERVER_RE.match(name):
            continue
        try:
            data = json.loads(value)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        reason = str(data.get("reason") or "")
        at = _int(data.get("at"))
        out.append(Note(server=name, at=at, since=_int(data.get("since")) or at,
                        reason=reason if reason in REASONS else "no_answer"))
    return sorted(out, key=lambda n: (-n.at, n.server))
