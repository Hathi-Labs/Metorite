"""The 5xx counter of the sandbox door (SBX-5b3, Metorite task 4294).

Spec: ``project-docs/specs/agent_sandbox.md`` §6.5 condition 3 and §12.6
decision 20. "No door call answered 5xx" is a condition of a persist. So the
door counts each 5xx answer to a call with a live capability, under its own
key beside the refusal counter of ``sandbox_capabilities``.

**The key.** :data:`FAULTS_NAMESPACE` and the token hash, in the tenant Redis
wrapper bound to the org of the ROW that ``lookup`` read. Its life is the
life of the refusal counter: the seconds left of the row, plus
``CALLS_GRACE_S``. The middleware ``gateway/sandbox_door.py`` calls
:func:`count_fault` before it forwards the status, so the count exists
before the client reads the 5xx. It runs once for each request.

**A lost count.** When the INCR fails, :func:`count_fault` sets the mark
``refusal_count_lost`` on the row of the token, through the writer of
SBX-5b1 (``sandbox_capabilities._mark_lost_count``). A persist reads that
mark and refuses. So a lost 5xx count never reads as 0. It never raises,
because the middleware calls it inside ``send``.

**The reader.** :func:`door_faults` reads the count of one token. A read
error raises, and the persist refuses on it.

This module is outside the digest that ``test_sandbox_door_identity.py``
pins, on purpose: the store of the capability stays as SBX-5b1 left it. It
logs no token, no hash and no answer text.
Fence: ``tests/unit/test_user_tool_build.py::test_a_door_5xx_stops_the_persist``.
"""
from __future__ import annotations

import uuid

from acb_common import get_logger, tenant_redis

from acb_auth import sandbox_capabilities

_log = get_logger("acb_auth.sandbox_door_faults")

#: The Redis namespace of the 5xx count of one token (§12.6 decision 20).
FAULTS_NAMESPACE = "sandbox_door_5xx"


def is_fault(status: int) -> bool:
    """True for a 5xx status."""
    return 500 <= int(status) <= 599


async def count_fault(holder: sandbox_capabilities.DoorCall) -> None:
    """Add 1 to the 5xx count of the token of *holder*. With no row noted on
    the record (a 5xx before the lookup), it does nothing.

    The key is the token hash under :data:`FAULTS_NAMESPACE`, in the org of
    the row. A Redis failure sets the mark of the row and logs the class of
    the error only. It never raises."""
    if not holder.token_sha256:
        return
    try:
        client = tenant_redis.get_tenant_redis()
        with tenant_redis.organization_scope(holder.token_org):
            counter = tenant_redis.key(FAULTS_NAMESPACE, holder.token_sha256)
            pipe = client.pipeline(transaction=True)
            pipe.incr(counter)
            pipe.expire(counter, max(holder.token_seconds_left, 1)
                        + sandbox_capabilities.CALLS_GRACE_S)
            await pipe.execute()
    except Exception as exc:
        _log.warning("sandbox.door_fault_count_failed", org=holder.token_org or None,
                     error=type(exc).__name__)
        # The writer of the mark catches every exception itself.
        await sandbox_capabilities._mark_lost_count(holder, type(exc).__name__)


async def door_faults(org: str, token_sha256: str) -> int:
    """The 5xx count of one token. A missing key counts 0. A read error
    raises. *org* comes from the run binding, never from tool input (R5e).
    Raises ``ValueError`` for an *org* that is not a UUID and for an empty
    hash, before any read."""
    try:
        org_id = str(uuid.UUID(str(org)))
    except ValueError:
        raise ValueError("org is not a UUID") from None
    if not isinstance(token_sha256, str) or not token_sha256:
        raise ValueError("token_sha256 is required")
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(org_id):
        (count,) = await client.mget([tenant_redis.key(FAULTS_NAMESPACE, token_sha256)])
    return int(count or 0)


__all__ = ["FAULTS_NAMESPACE", "count_fault", "door_faults", "is_fault"]
