"""The ONE writer of ``control_audit``, the record of each act.

Spec: ``operator_signin_and_record.md`` §4.1 · §7.1 done-whens 15 to 21.
Task 6971.

A neutral module, because ``app_releases.py`` must not import ``main``. ``main``
re-exports :func:`write_audit` as ``_audit``.

⚠️ **The CREDENTIAL makes the actor.** An :class:`Actor` is a name AND a kind,
and no default exists for either. ``STAFF`` comes from a proved session only
(:attr:`customer_console.auth.StaffIdentity.actor_kind`, and the sign-in that
makes the session). No request field and no header can set it. A member who
uses the address of a staff person stays ``MEMBER``.

Fences: ``tests/unit/test_operator_record.py`` reads each call and each INSERT.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

__all__ = ["TARGET_KINDS", "Actor", "ActorKind", "write_audit"]

#: * ``staff``: a person with a ``cc_sess_`` session.
#: * ``breakglass``: the shared key, which names nobody.
#: * ``member``: a person of a customer, whom the customer's box vouched for.
#: * ``deployment``: a key of a customer or of its box, with no person in it.
#: * ``system``: our own job, or a provider's signed webhook.
ActorKind = Literal["staff", "breakglass", "member", "deployment", "system"]

#: The kinds that come through an operator route. Their rows must name a target.
_OPERATOR_KINDS: frozenset[str] = frozenset({"staff", "breakglass"})

#: Each word of ``target_kind``. OPC-ID-5 reads these words for the stamp
#: "last changed by", so a rename breaks the history of a target.
TARGET_KINDS: frozenset[str] = frozenset({
    "app",
    "app_release",
    "credit_price",
    "discount",
    "feed",
    "form",
    "member",
    "model",
    "operator",
    "order",
    "org",
    "org_key",
    "provider_key",
    "route",
    "tier",
    "tier_rate",
})

#: A btree refuses an entry over about 2,700 bytes, and the INSERT would fail.
#: 512 characters are at most 2,048 bytes in UTF-8.
_TARGET_ID_MAX = 512


@dataclass(frozen=True)
class Actor:
    """Who did the act, and which kind of credential proved it."""

    name: str
    kind: ActorKind


def write_audit(
    conn: Connection,
    org_id: str | None,
    action: str,
    detail: Mapping[str, Any],
    *,
    actor: Actor,
    target_kind: str | None = None,
    target_id: str | None = None,
) -> None:
    """Write one row, in the transaction of the caller.

    Raises ``ValueError`` for an operator act that names no target. ⚠️ Some
    callers swallow each error, so there the row would go missing with no
    refusal. The source fence is what covers those calls.
    """
    if actor.kind in _OPERATOR_KINDS and not target_kind:
        raise ValueError(f"the record of {action!r} by {actor.kind} names no target_kind")
    conn.execute(
        text(
            "INSERT INTO control_audit "
            "(organization_id, actor, actor_kind, action, target_kind, target_id, detail) "
            "VALUES (:org, :actor, :kind, :action, :target_kind, :target_id, "
            "CAST(:detail AS jsonb))"
        ),
        {
            "org": org_id,
            "actor": actor.name,
            "kind": actor.kind,
            "action": action,
            "target_kind": target_kind,
            "target_id": None if target_id is None else str(target_id)[:_TARGET_ID_MAX],
            "detail": json.dumps(dict(detail)),
        },
    )
