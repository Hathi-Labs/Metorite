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

Fences: ``tests/unit/test_operator_record_source.py`` reads each call and each
INSERT. ``tests/unit/test_operator_record.py`` proves the behaviour (R8).
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

__all__ = [
    "ADDRESS_REMOVED",
    "TARGET_KINDS",
    "Actor",
    "ActorKind",
    "without_addresses",
    "write_audit",
]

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

#: The word that stands where an address stood.
ADDRESS_REMOVED = "[address]"

#: A TOKEN is a run with no space. A quoted name before the sign may hold one:
#: ``"john smith"@example.com``. Each repeat is possessive, so the read is linear.
#: U+FF20 is the full-width form of the sign.
_TOKEN = re.compile(r'(?:"[^"\n]++"(?=[@\uFF20])|\S)++')
_QUOTED_NAME = re.compile(r'"[^"\n]++"(?=[@\uFF20])')
_AT = re.compile(r"[@\uFF20]")

#: The signs that wrap a word. They stay, so the sentence stays readable.
_WRAPPING = "\"'`\u201C\u201D\u2018\u2019<>()[]{},.;:!?"

#: ⚠️ The ONE exception: a model name with a version, ``vertex/claude@2024``.
#: Its name part holds a ``/`` and its version is a number of one to three
#: parts. In practice no address looks like this. RFC 5321 does allow a ``/``
#: before the ``@``, and a host can be a bare number. So ``x/priya@2024`` would
#: stay. A version in words (``vertex/claude@latest``) goes, because
#: ``x/priya@corp`` has the same shape.
_MODEL = re.compile(
    r"[A-Za-z0-9._:-]++(?:/[A-Za-z0-9._:-]++)++@[0-9]++(?:\.[0-9]++){0,2}+"
)


def _clean_part(part: str) -> str:
    """*part*, or :data:`ADDRESS_REMOVED` between its wrapping signs."""
    core = part.strip(_WRAPPING)
    if not _AT.search(core) or not core.strip("@\uFF20"):
        return part  # no sign, or the sign alone
    start = part.index(core)
    return part[:start] + ADDRESS_REMOVED + part[start + len(core):]


def _clean_token(match: re.Match[str]) -> str:
    token = match[0]
    if not _AT.search(token) or _MODEL.fullmatch(token.strip(_WRAPPING)):
        return token
    token = _QUOTED_NAME.sub("name", token)  # its signs wrap no word
    # A path has no space, so only the segment that holds the sign goes.
    return "/".join(_clean_part(part) for part in token.split("/"))


def without_addresses(value: str) -> str:
    """*value* with :data:`ADDRESS_REMOVED` in place of each address.

    The ONE rule for "is this an address" in the free text of a record. The
    refusal record and the purge both use it. ⚠️ It does not judge the shape:
    each token with an ``@`` goes. ``member_email`` is a plain string, so
    ``priya@corp`` and ``a@[10.0.0.1]`` are addresses here too. A harmless word
    such as ``hello@1.0.0`` goes with them.
    """
    return _TOKEN.sub(_clean_token, value) if _AT.search(value) else value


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
