"""Inbound webhook trigger — the one public route in the package (spec F8).

``POST /workflows/hooks/{hook_token}``: the token IS the credential — an
unguessable per-workflow ``secrets.token_urlsafe(24)`` minted at creation.
Defense in depth on top of the token: optional HMAC (an enabled webhook
trigger whose config carries ``secret`` requires ``X-CC-Signature``, see
:func:`verify_hook_signature`), a per-token rate limit, a body-size cap, and
the run only fires when the workflow is published with an enabled webhook
trigger. Listed in ``main.PUBLIC_ROUTES`` and the router's exempt set.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from typing import Any

from fastapi import HTTPException, Request

# H4/H6 and H-328 part (c): a service-identity route, not a member request.
# The caller authenticates by the per-workflow `hook_token`, so no member
# resolves and no tenant is bound in context. The tenant is the org of the
# workflow row that the token names. The door loops over the orgs of
# `service._organization_ids()` (the one unbound read, a tenant-discovery
# site). It skips an org that is not on `WORKFLOW_UNATTENDED_ORGS` BEFORE it
# reads, and it reads the token in `_tenant_session(org)`. `hook_token` is
# UNIQUE over all orgs, so the first hit is the row. A token of an org that is
# not listed answers 404 "Unknown hook", the same as a bad token.
from gateway import signed_webhook
from gateway.routes.workflows import unattended
from gateway.routes.workflows.core import (
    HOOK_RATE_LIMIT_PER_MINUTE,
    MAX_TRIGGER_PAYLOAD_BYTES,
    _log,
    _tenant_session,
    parse_jsonb,
    router,
)
from gateway.routes.workflows.service import (
    _MEMBER_BLIND_REASON,
    DuplicateDelivery,
    RunRejected,
    _member_blind_write_nodes,
    _organization_ids,
    load_version_serialized,
    start_run,
)
from sqlalchemy import text

_RATE: dict[str, deque[float]] = {}

#: The Redis namespace of the signatures that the hook of a workflow used.
_HOOK_USED = "workflow-webhook"

#: ``<time>.`` at the start of a body, for each time from the year 2001 on. A longer
#: number counts too: a sender may sign milliseconds by mistake, and that request
#: must not pass in the older format.
_TIMED_BODY = re.compile(rb"[0-9]{10,}\.")

#: The longest delivery key that the door accepts. A longer key answers 400,
#: because a cut key could make two deliveries equal.
MAX_DELIVERY_KEY_CHARS = 200

#: WS-STU I10b. The 503 of the hook door when the check of the pause could not
#: run. It names no provider, because the caller is outside the org.
HOOK_PAUSE_UNCHECKED = "This workflow could not be checked, so it started nothing. Try again later."


def _rate_limited(token: str) -> bool:
    now = time.monotonic()
    bucket = _RATE.setdefault(token, deque())
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= HOOK_RATE_LIMIT_PER_MINUTE:
        return True
    bucket.append(now)
    return False


def verify_hook_signature(
    secret: str, body: bytes, presented: str | None, sent_at: str | None,
    *, needs_time: bool = False,
) -> str | None:
    """Check the signature, or raise 401. Gives back a signature that works once.

    Two formats (task 7556). With ``X-CC-Timestamp`` the signature covers
    ``<time>.<body>``, as on the agent webhook, and the caller must claim it.
    With no time it covers the body only, which each sender from before uses.
    Such a request gives back ``None``: it has no time, so it can come again.
    *needs_time* is the setting of the trigger that refuses this format.

    ⚠️ The two must not pass for each other. A captured request with a time is
    also a good signature of the BODY ``<time>.<body>`` in the old format. So
    that format refuses a body that starts with a time.
    """
    if (sent_at or "").strip():
        return signed_webhook.timed_signature(secret, body, presented, sent_at)
    signed_webhook.signature_of(secret, body, presented)
    if needs_time or _TIMED_BODY.match(body):
        raise HTTPException(
            status_code=401,
            detail=f"Send the time in {signed_webhook.TIMESTAMP_HEADER}, and sign "
            "'<time>.<body>'.",
        )
    return None


def delivery_key(request: Request) -> str | None:
    """The delivery id of this POST, or ``None`` when the sender sends none.

    The ``Idempotency-Key`` header wins, then ``X-CC-Delivery``. A key over
    :data:`MAX_DELIVERY_KEY_CHARS` answers 400. No key means no dedupe.
    """
    for name in ("Idempotency-Key", "X-CC-Delivery"):
        value = (request.headers.get(name) or "").strip()
        if not value:
            continue
        if len(value) > MAX_DELIVERY_KEY_CHARS:
            raise HTTPException(status_code=400, detail=f"{name} is too long")
        return value
    return None


def _payload_of(body: bytes) -> dict[str, Any]:
    """The body as the payload of the trigger. A body that is no JSON goes under ``raw``."""
    try:
        payload = json.loads(body.decode()) if body else {}
    except (ValueError, UnicodeDecodeError):
        return {"raw": body.decode(errors="replace")[:10000]}
    return payload if isinstance(payload, dict) else {"body": payload}


async def _read_hook(org: str, hook_token: str) -> tuple[Any, Any, Any, Any] | None:
    """The workflow, its webhook trigger, its version and the facts of the
    pause (WS-STU I10b, ``publish.pause_facts``), in ONE org.

    Returns ``None`` when the token names no workflow of *org*.
    """
    from gateway.routes.workflows import publish  # late: publish imports service

    async with _tenant_session(org) as db:
        row = (
            await db.execute(
                text(
                    "SELECT id, name, status, latest_version, variables, "
                    "organization_id FROM workflows WHERE hook_token = :token"
                ),
                {"token": hook_token},
            )
        ).fetchone()
        if row is None:
            return None
        trigger = (
            await db.execute(
                text(
                    "SELECT config FROM workflow_triggers "
                    "WHERE workflow_id = :wid AND kind = 'webhook' AND enabled "
                    "LIMIT 1"
                ),
                {"wid": str(row.id)},
            )
        ).fetchone()
        serialized = None
        facts = None
        if trigger is not None and row.status == "published" and row.latest_version:
            serialized = await load_version_serialized(
                db,
                str(row.id),
                int(row.latest_version),
            )
            if serialized is not None:
                facts = await publish.pause_facts(
                    db, str(row.organization_id), str(row.id), int(row.latest_version)
                )
    return row, trigger, serialized, facts


async def _refuse_paused(org: str, workflow_id: str, facts: Any) -> None:
    """409 when the trigger of the workflow is paused (WS-STU I10b), and 503
    when the check could not run. A paused workflow writes no run row and does
    not use up the delivery key. The caller is outside the org, so neither
    answer names a provider."""
    from gateway.routes.workflows import publish  # late: publish imports service

    try:
        paused = await publish.trigger_pause(org, facts)
    except publish.PauseUnchecked as exc:
        _log.warning("workflows.hook_pause_check_failed", workflow_id=workflow_id,
                     error=str(exc))
        raise HTTPException(status_code=503, detail=HOOK_PAUSE_UNCHECKED,
                            headers={"Retry-After": "30"}) from exc
    if paused is not None:
        _log.info("workflows.trigger_paused", workflow_id=workflow_id)
        raise HTTPException(status_code=409, detail=publish.HOOK_PAUSED_TEXT)


@router.post("/hooks/{hook_token}", status_code=202)
async def workflow_hook(hook_token: str, request: Request) -> dict[str, Any]:
    if _rate_limited(hook_token):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    body = await request.body()
    if len(body) > MAX_TRIGGER_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Payload too large")
    key = delivery_key(request)

    found = None
    for org in await _organization_ids():
        if not unattended.org_allowed(org):
            continue  # an org that is not listed reads nothing
        found = await _read_hook(org, hook_token)
        if found is not None:
            break
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown hook")
    row, trigger, serialized, facts = found
    # The org of the ROW, never the ambient tenant and never input.
    row_org = str(row.organization_id)
    if trigger is None or row.status != "published" or not row.latest_version:
        # The token was right, but nothing may fire: say so honestly
        # without leaking whether the token exists to guessers (the 404
        # above covers guessing; this is a configured caller).
        raise HTTPException(
            status_code=409,
            detail="Workflow is not published with an enabled webhook trigger",
        )
    config = parse_jsonb(trigger.config, {}) or {}
    secret = str(config.get("secret") or "")
    signature = None
    if secret:
        signature = verify_hook_signature(
            secret,
            body,
            request.headers.get(signed_webhook.SIGNATURE_HEADER),
            request.headers.get(signed_webhook.TIMESTAMP_HEADER),
            needs_time=bool(config.get("needs_time")),
        )
    if serialized is None:
        raise HTTPException(status_code=500, detail="Published version missing")
    if _member_blind_write_nodes(serialized):
        # A task node writes `pm_tasks` with no member check, and a webhook
        # has no member to check. So the door refuses, as the scan does.
        raise HTTPException(
            status_code=409,
            detail=f"This workflow can change Projects tasks, so a webhook cannot "
            f"start it yet. {_MEMBER_BLIND_REASON}",
        )
    # WS-STU I10b: after the signature and the member-blind check, so a
    # caller without the secret learns nothing.
    await _refuse_paused(row_org, str(row.id), facts)
    variables = parse_jsonb(row.variables, {})

    payload = _payload_of(body)
    if signature is not None:
        # Last, so a refusal above does not use the signature up. The workflow is a
        # part of the key: one signed event may go to two hooks with one secret.
        await signed_webhook.claim(row_org, _HOOK_USED, str(row.id), signature)

    try:
        run_id = await start_run(
            workflow_id=str(row.id),
            workflow_name=row.name,
            version=int(row.latest_version),
            serialized=serialized,
            trigger_kind="webhook",
            trigger_payload=payload,
            variables=variables,
            started_by="webhook",
            organization_id=row_org,
            delivery_key=key,
        )
    except DuplicateDelivery as dup:
        _log.info("workflows.hook_duplicate", workflow_id=str(row.id), run_id=dup.run_id)
        return {"run_id": dup.run_id, "status": "duplicate"}
    except RunRejected as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    _log.info("workflows.hook_fired", workflow_id=str(row.id), run_id=run_id)
    return {"run_id": run_id, "status": "queued"}
