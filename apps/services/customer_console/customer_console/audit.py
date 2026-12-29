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
from datetime import date, time
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console.keys import without_keys, without_whole_keys

__all__ = [
    "ADDRESS_REMOVED",
    "SECRET_FIELDS",
    "TARGET_KINDS",
    "Actor",
    "ActorKind",
    "changes",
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
    "deployment",
    "deployment_key",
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

#: The field names that no record may hold, at any depth (done-when 24).
#: ``key_prefix`` and ``token_changed`` are other names, and they stay legal.
SECRET_FIELDS: frozenset[str] = frozenset({
    "challenge", "code", "key", "key_hash", "secret", "secret_enc", "ticket", "token",
})

#: The field names that hold words a person typed. There the secret half of a key
#: goes too, and not only a whole key. Any other field can hold a long model name,
#: and such a name has the shape of a secret half.
_TYPED_FIELDS: frozenset[str] = frozenset({
    "description", "form", "form_id", "label", "name", "note", "path", "previous_name",
    "reason", "reference", "why",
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


#: A NUL, and one half of a surrogate pair alone. JSON may carry both. Postgres holds
#: neither, so a query with one raises, and a record with one is lost.
_NOT_STORABLE = re.compile("[\x00\ud800-\udfff]")


def storable(value: str) -> str:
    """*value* with a replacement mark for each sign that Postgres cannot hold.

    The ONE rule. A record keeps the answer. A reader compares it with *value*, and
    a difference means that no row can hold such a text.
    """
    return _NOT_STORABLE.sub("\ufffd", value)


def _without_keys_of_ours(value: Any, *, field: str | None = None) -> Any:
    """*value* with no API key of ours, at any depth (task 7040).

    ⚠️ It reads each string BEFORE ``json.dumps``. In the JSON text a letter can
    be an escape such as ``\\u00cc``, and a cut through it breaks the row.
    """
    if isinstance(value, str):
        return without_keys(value) if field in _TYPED_FIELDS else without_whole_keys(value)
    if isinstance(value, Mapping):
        return {
            # A map inside a typed field is typed too.
            without_whole_keys(k) if isinstance(k, str) else k:
                _without_keys_of_ours(v, field=field if field in _TYPED_FIELDS else k)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_without_keys_of_ours(v, field=field) for v in value]
    return value


def _refuse_secret_fields(value: Any) -> None:
    if isinstance(value, Mapping):
        if found := SECRET_FIELDS & set(value):
            raise ValueError(f"a record never holds the field {sorted(found)}")
        for inner in value.values():
            _refuse_secret_fields(inner)
    elif isinstance(value, list | tuple):
        for inner in value:
            _refuse_secret_fields(inner)


def _plain(value: Any) -> Any:
    """A database value as JSON. ``json.dumps`` fails on a Decimal and a time."""
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else str(value)
    if isinstance(value, date | time):  # a datetime is a date
        return value.isoformat()
    return value


def changes(
    old: Mapping[str, Any] | None,
    new: Mapping[str, Any],
    *,
    beside: str | None = None,
) -> dict[str, Any]:
    """The ``old`` and the ``new`` of a record: only the fields that changed.

    The ONE builder of the two sides (OPC-ID-4). Give it two rows that the
    DATABASE returned, so a value that the column rounds is no false change.
    ``None`` for *old* means that no row was there, so each old value is null.
    With no change, both sides are empty and ``changed`` is false.

    *beside* names a field that is no change by itself: the date of a price.
    It goes in the record only when another field changed.

    Raises ``ValueError`` for a field of :data:`SECRET_FIELDS`, also when that
    field did not change.
    """
    old = old or {}
    _refuse_secret_fields(old)
    _refuse_secret_fields(new)
    moved = [f for f in new if old.get(f) != new[f]]
    if not [f for f in moved if f != beside]:
        return {"old": {}, "new": {}, "changed": False}
    return {
        "old": {f: _plain(old.get(f)) for f in moved},
        "new": {f: _plain(new[f]) for f in moved},
    }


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

    Raises ``ValueError`` for a detail with a field of :data:`SECRET_FIELDS`, at
    any depth, and for an operator act that names no target. ⚠️ Some
    callers swallow each error, so there the row would go missing with no
    refusal. The source fence is what covers those calls.

    ⚠️ No field of *detail* and no *target_id* keeps a whole key of ours (task
    7040). A field of :data:`_TYPED_FIELDS` loses the secret half alone too. A
    door that writes the same words to another table masks them itself, with
    ``keys.without_keys``. So does a door that CUTS them, because a cut secret
    has no shape.
    """
    _refuse_secret_fields(detail)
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
            # Mask first and cut second: half a key can miss the shape.
            "target_id": (
                None if target_id is None
                else without_whole_keys(str(target_id))[:_TARGET_ID_MAX]
            ),
            "detail": json.dumps(_without_keys_of_ours(detail)),
        },
    )
