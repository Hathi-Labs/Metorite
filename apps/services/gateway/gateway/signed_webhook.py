"""The time and the one use of a signed webhook (tasks 7476 and 7556).

A signature over the body only is good for ever: somebody who captures one request
can send it again and again. So a sender puts the time in :data:`TIMESTAMP_HEADER`
and signs ``<time>.<raw body>``. :func:`check_time` bounds the time, and
:func:`claim` lets each signature work once.

Two doors use this module, and no door keeps a copy. ``/agent/webhook/{source}``
needs the time on each request. ``/workflows/hooks/{token}`` takes it when the
sender gives it, because senders with the older format use that door today.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import time

from acb_common import get_logger, tenant_redis
from fastapi import HTTPException

_log = get_logger(__name__)

#: The signature of the sender, in hex, with or without ``sha256=``.
SIGNATURE_HEADER = "X-CC-Signature"
#: The time of the sender, in whole seconds since 1970. The signature covers it.
TIMESTAMP_HEADER = "X-CC-Timestamp"
#: How far the time of a webhook may be from ours, in seconds.
WINDOW_S = 300
#: How long the claim of a signature may wait for Redis, in seconds.
CLAIM_S = 3.0


def signature_of(secret: str, signed: bytes, presented: str | None) -> str:
    """The HMAC-SHA256 of *signed*, or 401 when *presented* is not that one."""
    supplied = (presented or "").strip()
    if supplied.startswith("sha256="):
        supplied = supplied[len("sha256="):]
    expected = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")
    return expected


def timed_signature(
    secret: str, body: bytes, presented: str | None, sent_at: str | None,
) -> str:
    """The signature over ``<time>.<body>``, or 401 for a bad one or a time that is not now."""
    stamp = (sent_at or "").strip()
    signature = signature_of(secret, stamp.encode() + b"." + body, presented)
    if not re.fullmatch(r"[0-9]{1,12}", stamp) or abs(time.time() - int(stamp)) > WINDOW_S:
        raise HTTPException(
            status_code=401,
            detail=f"{TIMESTAMP_HEADER} must be the time now, in seconds since 1970.",
        )
    return signature


async def claim(organization_id: str, namespace: str, *parts: str) -> None:
    """Use the signature in *parts* once, or raise: 409 the second time, 503 with no Redis.

    Redis is down, or it does not answer -> no run starts (fail closed), as for
    the nonce of an agent write. The key lives longer than the window of the
    time. ⚠️ One signature starts an event at most once, and a fault after the
    claim uses it up. The sender then signs the event again with a new time, so
    an event whose answer got lost can start twice."""
    try:
        async with asyncio.timeout(CLAIM_S):
            with tenant_redis.organization_scope(organization_id):
                fresh = await tenant_redis.get_tenant_redis().set(
                    tenant_redis.key(namespace, *parts), "1", nx=True, ex=2 * WINDOW_S + 60,
                )
    except tenant_redis.OUTAGE_ERRORS as exc:
        _log.warning("webhook.claim_failed", error=type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail="Webhooks are not available now. Sign the event again later, with a new time.",
            headers={"Retry-After": "2"},
        ) from None
    if not fresh:
        raise HTTPException(
            status_code=409,
            detail="This webhook was used already. Sign each event again with a new time.",
        )
