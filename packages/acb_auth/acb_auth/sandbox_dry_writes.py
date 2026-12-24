"""The dry write counts of the sandbox door (SBX-5c2a, Metorite task 4567).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.6, B3 part (a), option a1,
and done-when 43 to 46. A batch from a capability with no write scope (the
smoke round, and a run with ``write_scopes=()``) is a DRY batch. The gateway
(``gateway/sandbox_batch.py``) checks each row as for a write scope, holds
nothing and runs nothing. For each row that passes, it adds 1 to the count
of the write scope that the row needs. For each row that a check refuses,
and for a batch that a check refuses as a whole, it adds 1 to the dry
refusal count. The step engine reads the counts at the end of the round.

**The keys.** :data:`DRY_WRITES_NAMESPACE` with the token hash and the
scope, and :data:`DRY_REFUSALS_NAMESPACE` with the token hash. Each lives in
the tenant Redis wrapper bound to the org of the ROW that ``lookup`` read.
Its life is the life of the refusal counter: the seconds left of the row,
plus ``CALLS_GRACE_S``.

**A lost count (fail closed).** When the INCR fails, :func:`count_dry` sets
the mark ``refusal_count_lost`` on the row of the token, as
``sandbox_door_faults`` does, and raises :class:`DryCountLost`. The batch
then answers 503. The middleware counts the 503 as a door 5xx, so the round
fails with ``smoke_door_5xx``. A persist also reads the mark and refuses.

**The reader.** :func:`dry_writes` reads the counts of one token. A read
error raises, and the step engine fails the round on it.

This module is outside the digest that ``test_sandbox_door_identity.py``
pins, on purpose: the store of the capability stays as SBX-5b1 left it. It
logs no token, no hash and no row text.
Fence: ``tests/unit/test_sandbox_door_writes.py::test_a_dry_batch_holds_nothing``.
"""
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger, tenant_redis

from acb_auth import agent_tokens, sandbox_capabilities

_log = get_logger("acb_auth.sandbox_dry_writes")

#: The Redis namespace of the dry write count of one token and one scope.
DRY_WRITES_NAMESPACE = "sandbox_dry_writes"
#: The Redis namespace of the dry refusal count of one token.
DRY_REFUSALS_NAMESPACE = "sandbox_dry_refusals"


class DryCountLost(Exception):
    """A dry count could not be written. The batch answers 503."""


@dataclass(frozen=True, slots=True)
class DryWrites:
    """The dry counts of one token: the rows by write scope, and the
    refusals."""

    scopes: Mapping[str, int] = field(default_factory=dict)
    refusals: int = 0

    @property
    def writes(self) -> int:
        """The rows that passed the checks, over all scopes."""
        return sum(self.scopes.values())

    @property
    def total(self) -> int:
        """Each counted row and refusal."""
        return self.writes + self.refusals


def _org(org: object) -> str:
    try:
        return str(uuid.UUID(str(org)))
    except ValueError:
        raise ValueError("org is not a UUID") from None


async def count_dry(*, org: str, token_sha256: str, seconds_left: int,
                    scopes: Mapping[str, int], refusals: int) -> None:
    """Add the dry counts of one batch to the keys of the token.

    *org*, *token_sha256* and *seconds_left* come from the live row that
    ``sandbox_capabilities.lookup`` read, never from the request. One MULTI
    block holds every INCR and its expiry. A Redis failure sets the mark of
    the row and raises :class:`DryCountLost`."""
    org_id = _org(org)
    if not isinstance(token_sha256, str) or not token_sha256:
        raise ValueError("token_sha256 is required")
    unknown = set(scopes) - sandbox_capabilities.SANDBOX_WRITE_SCOPES
    if unknown:
        raise ValueError("a dry count names a scope that is not a door write scope")
    ttl = max(int(seconds_left), 1) + sandbox_capabilities.CALLS_GRACE_S
    try:
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(org_id):
            pipe = client.pipeline(transaction=True)
            counted = False
            for scope, n in sorted(scopes.items()):
                key = tenant_redis.key(DRY_WRITES_NAMESPACE, token_sha256, scope)
                for _ in range(max(int(n), 0)):
                    pipe.incr(key)
                    counted = True
                pipe.expire(key, ttl)
            if refusals > 0:
                key = tenant_redis.key(DRY_REFUSALS_NAMESPACE, token_sha256)
                for _ in range(int(refusals)):
                    pipe.incr(key)
                pipe.expire(key, ttl)
                counted = True
            if counted:
                await pipe.execute()
    except Exception as exc:
        _log.warning("sandbox.dry_count_failed", org=org_id, error=type(exc).__name__)
        await _mark_lost_dry(org_id, token_sha256, type(exc).__name__)
        raise DryCountLost() from None


async def _mark_lost_dry(org: str, token_sha256: str, count_error: str) -> None:
    """Set ``refusal_count_lost`` on the row of the token, after a lost dry
    count. The statement and its limit are those of SBX-5b1. It catches
    every exception. A failed mark logs ``sandbox.dry_count_mark_failed``
    with the org and the two error classes only."""
    from sqlalchemy import text

    async def _work(session: Any) -> None:
        await session.execute(text(sandbox_capabilities._MARK_LIMIT_SQL))
        await session.execute(text(sandbox_capabilities._MARK_SQL), {
            "hash": token_sha256, "org": org})

    try:
        await asyncio.wait_for(agent_tokens._run(_work),
                               timeout=sandbox_capabilities._MARK_TIMEOUT_S)
    except Exception as exc:
        _log.warning("sandbox.dry_count_mark_failed", org=org, error=count_error,
                     mark_error=type(exc).__name__)


async def dry_writes(org: str, token_sha256: str) -> DryWrites:
    """The dry counts of one token. A missing key counts 0. A read error
    raises. *org* comes from the run binding, never from tool input (R5e).
    Raises ``ValueError`` for an *org* that is not a UUID and for an empty
    hash, before any read."""
    org_id = _org(org)
    if not isinstance(token_sha256, str) or not token_sha256:
        raise ValueError("token_sha256 is required")
    names = sorted(sandbox_capabilities.SANDBOX_WRITE_SCOPES)
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(org_id):
        keys = [tenant_redis.key(DRY_WRITES_NAMESPACE, token_sha256, name) for name in names]
        keys.append(tenant_redis.key(DRY_REFUSALS_NAMESPACE, token_sha256))
        values = await client.mget(keys)
    counts = {name: int(value) for name, value in zip(names, values[:-1], strict=True)
              if value is not None and int(value) > 0}
    return DryWrites(scopes=counts, refusals=int(values[-1] or 0))


__all__ = [
    "DRY_REFUSALS_NAMESPACE",
    "DRY_WRITES_NAMESPACE",
    "DryCountLost",
    "DryWrites",
    "count_dry",
    "dry_writes",
]
