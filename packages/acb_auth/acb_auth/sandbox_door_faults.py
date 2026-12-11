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
``refusal_count_lost`` on the row of the token (:func:`_mark_lost_fault`).
It runs the UPDATE of SBX-5b1 (``sandbox_capabilities._MARK_SQL``, with its
time limit) through the one unbound session of ``agent_tokens``. A persist
reads that mark and refuses. So a lost 5xx count never reads as 0. A failed
mark logs ``sandbox.door_fault_mark_failed``, so an operator can tell it
from ``sandbox.door_refusal_mark_failed``. It never raises, because the
middleware calls it inside ``send``.

**Accepted residual (decision 20).** A 5xx before ``lookup`` noted a row
(for example the 503 of ``deps`` when the database is down) counts
nothing. The key needs the org of the row. A database fault at the lookup
also stops the persist transaction in most cases, and the call count of
the token shows the gap.

**The reader.** :func:`door_faults` reads the count of one token. A read
error raises, and the persist refuses on it.

**The answers (SBX-12a, §12.12 decision 3).** The door also counts each
403, 404 and 429 answer to a call with a live capability, under
:data:`ANSWERS_NAMESPACE`, with the key life of the 5xx count. The
middleware calls :func:`count_answer` before it forwards the status, once
for each request. A lost count sets the same mark ``refusal_count_lost``,
and a failed mark logs ``sandbox.door_answer_mark_failed``.
:func:`door_answers` reads the count. A repair of a failed run starts only
when that count is 0, so a tool that got a 404 and then exited 1 gets no
repair.

**The mail reads (SBX-2b-1, §12.2).** The door also counts each 200 answer
to a call of the four CRM record timelines (:data:`MAIL_READ_PAIRS`), under
:data:`MAIL_READS_NAMESPACE`, with the key life of the 5xx count. Each of
these answers can hold the subject and the snippet of the member's own
mail. The middleware calls :func:`count_mail_read` before it forwards the
status, once for each request. A lost count sets the same mark
``refusal_count_lost``, and a failed mark logs
``sandbox.door_mail_mark_failed``. :func:`door_mail_reads` reads the count.
The orchestrator marks the run as one that read outside content when that
count is above 0 (Q3, D233.6), so ``build_tool`` shows the card.

This module is outside the digest that ``test_sandbox_door_identity.py``
pins, on purpose: the store of the capability stays as SBX-5b1 left it. It
logs no token, no hash and no answer text.
Fences: ``tests/unit/test_user_tool_build.py::test_a_door_5xx_stops_the_persist``,
``tests/unit/test_user_tool_repair.py::test_the_door_counts_its_answers`` and
``tests/unit/test_user_tool_repair.py::test_the_door_counts_its_mail_reads``.
"""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

from acb_common import get_logger, tenant_redis

from acb_auth import agent_tokens, sandbox_capabilities

_log = get_logger("acb_auth.sandbox_door_faults")

#: The Redis namespace of the 5xx count of one token (§12.6 decision 20).
FAULTS_NAMESPACE = "sandbox_door_5xx"
#: The Redis namespace of the answer count of one token (SBX-12a, §12.12
#: decision 3): each 403, 404 and 429 answer.
ANSWERS_NAMESPACE = "sandbox_door_answers"
#: The statuses that :func:`count_answer` counts.
ANSWER_STATUSES: frozenset[int] = frozenset({403, 404, 429})
#: The Redis namespace of the mail-read count of one token (SBX-2b-1).
MAIL_READS_NAMESPACE = "sandbox_door_mail_reads"
#: The door pairs whose 200 answer holds the member's own mail (SBX-2b-1,
#: §12.2 owner answer 7fce21c2 Q1). Only these four count. The module
#: timeline holds no mail, and the Email rows stay off the door (Q2).
MAIL_READ_PAIRS: frozenset[tuple[str, str]] = frozenset({
    ("GET", "/crm/leads/{record_id}/timeline"),
    ("GET", "/crm/deals/{record_id}/timeline"),
    ("GET", "/crm/contacts/{record_id}/timeline"),
    ("GET", "/crm/organizations/{record_id}/timeline"),
})


def is_fault(status: int) -> bool:
    """True for a 5xx status."""
    return 500 <= int(status) <= 599


def is_answer(status: int) -> bool:
    """True for a 403, a 404 or a 429 (SBX-12a)."""
    return int(status) in ANSWER_STATUSES


def is_mail_read(method: str, template: str, status: int) -> bool:
    """True for a 200 answer to a pair of :data:`MAIL_READ_PAIRS` (SBX-2b-1)."""
    return int(status) == 200 and (str(method).upper(), template) in MAIL_READ_PAIRS


async def _count(holder: sandbox_capabilities.DoorCall, namespace: str) -> None:
    """Add 1 to the count of *namespace* for the token of *holder*, in the
    org of the row, with the key life of the refusal counter. A Redis
    failure raises."""
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(holder.token_org):
        counter = tenant_redis.key(namespace, holder.token_sha256)
        pipe = client.pipeline(transaction=True)
        pipe.incr(counter)
        pipe.expire(counter, max(holder.token_seconds_left, 1)
                    + sandbox_capabilities.CALLS_GRACE_S)
        await pipe.execute()


async def count_fault(holder: sandbox_capabilities.DoorCall) -> None:
    """Add 1 to the 5xx count of the token of *holder*. With no row noted on
    the record (a 5xx before the lookup), it does nothing.

    The key is the token hash under :data:`FAULTS_NAMESPACE`, in the org of
    the row. A Redis failure sets the mark of the row and logs the class of
    the error only. It never raises."""
    if not holder.token_sha256:
        return
    try:
        await _count(holder, FAULTS_NAMESPACE)
    except Exception as exc:
        _log.warning("sandbox.door_fault_count_failed", org=holder.token_org or None,
                     error=type(exc).__name__)
        await _mark_lost_fault(holder, type(exc).__name__)


async def count_answer(holder: sandbox_capabilities.DoorCall) -> None:
    """Add 1 to the answer count of the token of *holder* (SBX-12a). With
    no row noted on the record, it does nothing.

    The key is the token hash under :data:`ANSWERS_NAMESPACE`, in the org of
    the row. A Redis failure sets the mark of the row and logs the class of
    the error only. It never raises."""
    if not holder.token_sha256:
        return
    try:
        await _count(holder, ANSWERS_NAMESPACE)
    except Exception as exc:
        _log.warning("sandbox.door_answer_count_failed", org=holder.token_org or None,
                     error=type(exc).__name__)
        await _mark_lost(holder, type(exc).__name__, "sandbox.door_answer_mark_failed")


async def count_mail_read(holder: sandbox_capabilities.DoorCall) -> None:
    """Add 1 to the mail-read count of the token of *holder* (SBX-2b-1).
    With no row noted on the record, it does nothing.

    The key is the token hash under :data:`MAIL_READS_NAMESPACE`, in the org
    of the row. A Redis failure sets the mark of the row and logs the class
    of the error only. It never raises."""
    if not holder.token_sha256:
        return
    try:
        await _count(holder, MAIL_READS_NAMESPACE)
    except Exception as exc:
        _log.warning("sandbox.door_mail_count_failed", org=holder.token_org or None,
                     error=type(exc).__name__)
        await _mark_lost(holder, type(exc).__name__, "sandbox.door_mail_mark_failed")


async def _mark_lost_fault(holder: sandbox_capabilities.DoorCall, count_error: str) -> None:
    """Set ``refusal_count_lost`` on the row of the token of *holder*, after
    a lost 5xx count. See :func:`_mark_lost`."""
    await _mark_lost(holder, count_error, "sandbox.door_fault_mark_failed")


async def _mark_lost(holder: sandbox_capabilities.DoorCall, count_error: str,
                     event: str) -> None:
    """Set ``refusal_count_lost`` on the row of the token of *holder*, after
    a lost count. The statement and its limit are those of SBX-5b1. It is
    keyed on the hash and the org that ``lookup`` noted, never on a value of
    the request. It catches every exception, and a failed mark logs *event*
    with the org and the two error classes only."""
    from sqlalchemy import text

    async def _work(session: Any) -> None:
        await session.execute(text(sandbox_capabilities._MARK_LIMIT_SQL))
        await session.execute(text(sandbox_capabilities._MARK_SQL), {
            "hash": holder.token_sha256, "org": holder.token_org})

    try:
        await asyncio.wait_for(agent_tokens._run(_work),
                               timeout=sandbox_capabilities._MARK_TIMEOUT_S)
    except Exception as exc:
        _log.warning(event, org=holder.token_org or None,
                     error=count_error, mark_error=type(exc).__name__)


async def _read(org: str, token_sha256: str, namespace: str) -> int:
    try:
        org_id = str(uuid.UUID(str(org)))
    except ValueError:
        raise ValueError("org is not a UUID") from None
    if not isinstance(token_sha256, str) or not token_sha256:
        raise ValueError("token_sha256 is required")
    client = tenant_redis.get_tenant_redis()
    with tenant_redis.organization_scope(org_id):
        (count,) = await client.mget([tenant_redis.key(namespace, token_sha256)])
    return int(count or 0)


async def door_faults(org: str, token_sha256: str) -> int:
    """The 5xx count of one token. A missing key counts 0. A read error
    raises. *org* comes from the run binding, never from tool input (R5e).
    Raises ``ValueError`` for an *org* that is not a UUID and for an empty
    hash, before any read."""
    return await _read(org, token_sha256, FAULTS_NAMESPACE)


async def door_answers(org: str, token_sha256: str) -> int:
    """The answer count of one token (SBX-12a): each 403, 404 and 429. A
    missing key counts 0. A read error raises. *org* comes from the run
    binding, never from tool input (R5e). Raises ``ValueError`` for an *org*
    that is not a UUID and for an empty hash, before any read."""
    return await _read(org, token_sha256, ANSWERS_NAMESPACE)


async def door_mail_reads(org: str, token_sha256: str) -> int:
    """The mail-read count of one token (SBX-2b-1): each 200 answer of a
    pair of :data:`MAIL_READ_PAIRS`. A missing key counts 0. A read error
    raises. *org* comes from the run binding, never from tool input (R5e).
    Raises ``ValueError`` for an *org* that is not a UUID and for an empty
    hash, before any read."""
    return await _read(org, token_sha256, MAIL_READS_NAMESPACE)


__all__ = ["ANSWERS_NAMESPACE", "ANSWER_STATUSES", "FAULTS_NAMESPACE", "MAIL_READS_NAMESPACE",
           "MAIL_READ_PAIRS", "count_answer", "count_fault", "count_mail_read", "door_answers",
           "door_faults", "door_mail_reads", "is_answer", "is_fault", "is_mail_read"]
