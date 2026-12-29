"""Task 7239: a daily count of the answers of a local connector, for each org.

Spec: ``project-docs/specs/integrations_console.md`` §3.8.15.9. COUNTS ONLY.
A key holds an org, a day and a word of :data:`KEYS`. It never holds a person, a
server name, a tool name, an argument, an answer or an error text.

The day is the day in India. Each call counts in exactly ONE key. ``not_connected`` is not a call: it counts
a turn that could not use a connector.

* ``ok``: a whole answer.
* ``cut``: a shortened answer that came.
* a kind of ``outside_failures.KINDS``: a failure with no answer.
* ``other_error``: each other failure. It includes the connector's own error
  codes, because the connector does not send them to the box.

The counter is off unless ``CONNECTOR_HEALTH_ORGS`` names the org (or ``*``).
:func:`read_day` gives None, "not measured", when it holds nothing for the day,
so a day with no count never reads as zero. A Redis fault never fails a call.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

from acb_common._log import get_logger
from acb_common.outside_failures import KINDS
from acb_common.tenant_redis import TenantKey, get_tenant_redis, organization_scope

_log = get_logger("acb_common.connector_health")

NAMESPACE = "conn-health"
#: The closed list. A new failure kind that this list lacks counts as
#: ``other_error``, and ``tests/unit/test_connector_health.py`` fails.
KEYS: tuple[str, ...] = (
    "ok", "cut", "too_large", "timed_out", "busy", "needs_sign_in", "not_allowed",
    "refused", "daily_limit", "our_fault", "other_error", "not_connected")
TTL_SECONDS = 8 * 24 * 3600
WRITE_DEADLINE_SECONDS = 1.0
#: India has no daylight saving, so a fixed offset is exact.
INDIA = timezone(timedelta(hours=5, minutes=30))

#: The outcomes of the ``mcp.call`` line for a call that went to the server.
_REACHED = frozenset({"ok", "card_approved", "error", "timeout"})
_MORE = re.compile(r'"more"\s*:\s*true')
#: The Tally bridge says ``truncated``.
_TRUNCATED = re.compile(r'"truncated"\s*:\s*true')
_LIMIT_STOP = re.compile(r'"cut_by"\s*:\s*"limit"')


def _client() -> Any:
    """The tenant client. A test replaces this one function."""
    return get_tenant_redis()


def enabled(organization_id: object) -> bool:
    """True when ``CONNECTOR_HEALTH_ORGS`` holds the org, or holds ``*``."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common.settings import get_settings

        raw = str(getattr(get_settings(), "connector_health_orgs", "") or "")
    except Exception:  # a settings fault reads as off
        return False
    orgs = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in orgs or org in orgs


def is_cut(texts: Iterable[str]) -> bool:
    """True when an answer says that it is a part (``"more"`` or ``"truncated"``).

    A list that stopped at the ``limit`` that the model asked for is not cut."""
    return any(_TRUNCATED.search(t) or (_MORE.search(t) and not _LIMIT_STOP.search(t))
               for t in texts)


def classify(outcome: str, failure: str, cut: bool) -> str | None:
    """The one key of a call, or None for a call that never reached the server."""
    if outcome not in _REACHED:
        return None
    if failure:
        return failure if failure in KINDS and failure in KEYS else "other_error"
    if outcome == "timeout":
        return "timed_out"
    if outcome == "error":
        return "other_error"
    return "cut" if cut else "ok"


def india_day(now: datetime | None = None) -> date:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(INDIA).date()


async def _bump(key: TenantKey) -> None:
    r = _client()
    await r.incr(key)
    await r.expire(key, TTL_SECONDS)


async def count(org: str, key: str, *, now: datetime | None = None) -> bool:
    """Add ONE to *key* of *org* for today. Never raises."""
    if key not in KEYS or not enabled(org):
        return False
    try:
        with organization_scope(org):
            name = TenantKey(org, NAMESPACE, (india_day(now).isoformat(), key))
            await asyncio.wait_for(_bump(name), WRITE_DEADLINE_SECONDS)
        return True
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the class only
        _log.warning("connector_health.fault", op="count", error=type(exc).__name__)
        return False


async def read_day(org: str, day: date) -> dict[str, int] | None:
    """Each key of *day* (India) for *org*, or None for "not measured"."""
    if not enabled(org):
        return None
    try:
        with organization_scope(org):
            r = _client()
            keys = [TenantKey(org, NAMESPACE, (day.isoformat(), k)) for k in KEYS]
            values = await asyncio.wait_for(r.mget(keys), WRITE_DEADLINE_SECONDS)
        if all(v is None for v in values):
            return None
        return {k: max(0, int(v or 0)) for k, v in zip(KEYS, values, strict=True)}
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the class only
        _log.warning("connector_health.fault", op="read", error=type(exc).__name__)
        return None
