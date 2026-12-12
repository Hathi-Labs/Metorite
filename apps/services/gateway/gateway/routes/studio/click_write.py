"""The click write of a custom screen at the action door (STU-L1e, task 6191).

Spec: ``project-docs/specs/ai_studio_rows/L1.md``, section L1e, decision D5.
Owner answer 106acb63: a real click on Save stores a create or an update at
once, with no card. A delete still asks.

**What marks the call.** The parent page posts the direct write with the query
key ``click=<uuid>`` (:data:`MARKER`). It sends no ``ask`` and no
``request_id``, so the BFF signs the direct proof (L1c D1). The parent is the
gate of the click: it reads its own user activation, and it sends one write
for each activation (``ccBridge.ts``, ``pageClickGate``). This module holds
the two server halves that the direct path did not have: a cap for each
member, and one idempotency key for each click.

**The order.** ``invoke.invoke_action`` calls :func:`refusal` and then
:func:`admit` after the first check. So another org gets the one 404, and a
viewer gets ``read_only``, and neither spends a count or a slot.

1. :func:`key_of` reads the key from the query, before any read. A key that
   is not a canonical UUID is 422 ``bad_click``.
2. :func:`refusal`: the call must be direct, not a preview, on an org that
   ``STUDIO_SCREEN_CLICK_WRITES_ORGS`` holds, for an ``object:<name>.create``
   or ``.update`` (:data:`EXECUTORS`). Each other call gets
   ``approval_required``. So a click never deletes, renders, runs a logic
   module or a door op.
3. :func:`admit`, with no session open:

   * The cap of the member: ``acb_common.door_limiter.take``, the one counter
     of a door, with :data:`WINDOWS`. The member is a keyed hash
     (``door_limiter.address_hash``), so no key holds an address. Over the cap
     is 429 ``click_capped`` with ``Retry-After``.
   * The key: ONE ``SET NX EX`` slot (:data:`KEY_TTL_S`) for each key of the
     member, through ``acb_common.tenant_redis``. A slot that exists is 409
     ``click_repeated``, and the door writes nothing.
   * A Redis fault is 503 ``store_busy``. The door fails closed.

4. :func:`release`: a write that did not run gives its key back, as
   ``agent_edge/idempotency.py`` does for a refusal. A raw fault keeps the
   slot, because the door cannot tell if a row exists.

**Tenancy (R5).** Each key is ``cc:<org>:...``. The org is the org of the
session, bound with ``tenant_redis.organization_scope``. The member is the
session's address. No value comes from the body or the path.

**What it does not do.** A direct call with the proof and with no ``click``
key runs as before (the Save of a built-in block). The flag binds the parent
and a marked call only.

Fences: ``tests/unit/test_studio_click_write.py`` and the L1e cases of
``tests/unit/test_studio_code_screen_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any

from acb_common import door_limiter, get_logger, tenant_redis
from fastapi import HTTPException, Request
from gateway.routes.studio import flags

__all__ = [
    "BAD_CLICK", "CAPPED", "DOOR_ID", "EXECUTORS", "KEY_TTL_S", "MARKER", "NAMESPACE",
    "REPEATED", "WINDOWS", "Admit", "admit", "key_of", "refusal", "release",
]

_log = get_logger("gateway.studio.click_write")

#: The query key of a click write.
MARKER = "click"

#: The shape of a key: a canonical UUID in lower case, as ``crypto.randomUUID``
#: makes it.
_KEY = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

#: The only writes that a click opens: the create and the update of an object.
EXECUTORS: frozenset[tuple[str, str | None]] = frozenset(
    {("object", "create"), ("object", "update")})

#: The door id and the action of the cap in ``door_limiter``. The keys are
#: ``cc:<org>:door-rl:studio-click:write:<window>:<bucket>:<member hash>``.
DOOR_ID = "studio-click"
_LIMIT_ACTION = "write"

#: The cap of one member, in one org. Working defaults: the owner confirms them
#: at the preview of L1e.
WINDOWS: tuple[door_limiter.Window, ...] = (
    door_limiter.Window("minute", 60, 30),
    door_limiter.Window("day", 86_400, 2_000),
)

#: The namespace of a key slot: ``cc:<org>:studio-click:<member hash>:<key>``.
NAMESPACE = "studio-click"

#: The life of a key slot: 24 hours.
KEY_TTL_S = 24 * 60 * 60

BAD_CLICK = "bad_click"
BAD_CLICK_TEXT = "Send click as one UUID, or send no click key."
CAPPED = "click_capped"
CAPPED_TEXT = "You saved many changes in a short time, so wait a moment and save again."
REPEATED = "click_repeated"
REPEATED_TEXT = "This click already sent its change, so click Save again to make a new change."


@dataclass(frozen=True, slots=True)
class Admit:
    """The answer of :func:`admit`. ``code`` is None when the write may run.
    Else it is :data:`CAPPED`, :data:`REPEATED` or ``busy``, and
    ``retry_after`` is the wait of a cap in seconds."""

    code: str | None
    retry_after: int = 0


def key_of(request: Request) -> str | None:
    """The click key of the query, or None with no key. A key of any other
    shape is 422 :data:`BAD_CLICK`, so a typo never falls through to a plain
    direct write."""
    found = request.query_params.get(MARKER)
    if found is None:
        return None
    if not isinstance(found, str) or not _KEY.fullmatch(found):
        raise HTTPException(status_code=422, detail={"code": BAD_CLICK, "message": BAD_CLICK_TEXT})
    return found


def refusal(source: str, op: str | None, *, direct: bool, preview: bool,
            organization_id: str | None) -> bool:
    """True when a call with a click key must get ``approval_required``: it
    is not direct, it is a preview, the flag leaves the org out, or the
    action is not a create or an update of an object."""
    return (not direct or preview or not flags.screen_click_writes_allowed(organization_id)
            or (source, op) not in EXECUTORS)


def _member(member: str) -> str:
    """The keyed hash of the member, the same one for the cap and the slot."""
    return door_limiter.address_hash(DOOR_ID, member)


def _slot(member: str, key: str) -> Any:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return tenant_redis.key(NAMESPACE, _member(member), digest)


async def admit(organization_id: str, member: str, key: str) -> Admit:
    """Count the click against the cap of the member, then claim its key.
    The org is the session's, never request input."""
    try:
        verdict = await door_limiter.take(organization_id, DOOR_ID, _LIMIT_ACTION,
                                          _member(member), WINDOWS)
    except door_limiter.LimiterUnavailable:
        _log.warning("studio.click.cap_unavailable")
        return Admit("busy")
    if not verdict.allowed:
        return Admit(CAPPED, verdict.retry_after)
    try:
        with tenant_redis.organization_scope(organization_id):
            claimed = await tenant_redis.get_tenant_redis().set(
                _slot(member, key), "1", nx=True, ex=KEY_TTL_S)
    except tenant_redis.OUTAGE_ERRORS as exc:
        _log.warning("studio.click.slot_unavailable", error=type(exc).__name__)
        return Admit("busy")
    return Admit(None) if claimed else Admit(REPEATED)


async def release(organization_id: str, member: str, key: str) -> None:
    """Give back the key of a write that did not run. Best effort: a failure
    logs and does not raise, because the write did not happen."""
    try:
        with tenant_redis.organization_scope(organization_id):
            await tenant_redis.get_tenant_redis().delete(_slot(member, key))
    except tenant_redis.OUTAGE_ERRORS as exc:
        _log.warning("studio.click.release_failed", error=type(exc).__name__)
