"""The sent mark of an email card of the chat (task 5642, Rung 0).

``email_app_master_plan.md`` §18.9.2. A Send of a reply card or a new-mail
card leaves ONE mark, keyed by the card id, in tenant Redis. The mark says
what became of the card, and when:

* ``sending``: the late act of a parked card claimed it (``late_card``).
* ``sent`` and ``saved``: the act sent the mail, or saved the draft.
* ``not_sent``: the late act refused the card, and nothing went.
* ``unknown``: the send started, and the mail server did not confirm it.

The mark gives words, never the guard. The guard of exactly once is the claim
of the card's ask row (``pending_ask.move_ask``, one Postgres statement) and
the take of the card record (``GETDEL``). The mark lets a second press say
"Already sent at 14:05" in place of "the card expired".

The mark lives as long as the card record (:func:`card_record_ttl_s`), and
the record lives as long as the ask row of the card (168 hours by default).
So a parked card that the member answers a day later still finds its record.

The mark holds the state, the time and the provider id of the mail. It holds
no address, no subject and no text. The one log line of a send names the card
id and the provider id only (``email.card_sent``).

Each key goes through ``acb_common.tenant_redis`` (R5). Fences:
``tests/unit/test_late_card_send.py`` and ``tests/unit/test_late_card_send_r8.py``.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext
from gateway.routes.email.core import _log

#: The Redis namespace of the marks (``cc:<org>:email-card-sent:<card id>``).
NAMESPACE = "email-card-sent"

SENDING = "sending"
SENT = "sent"
SAVED = "saved"
NOT_SENT = "not_sent"
UNKNOWN = "unknown"
STATES = frozenset({SENDING, SENT, SAVED, NOT_SENT, UNKNOWN})

#: The life of a card record when the settings cannot be read: 168 hours.
_DEFAULT_TTL_S = 168 * 3600
#: A record outlives its ask row by this margin, as the old record outlived
#: the hour of a card by 100 seconds.
_MARGIN_S = 100


def card_record_ttl_s() -> int:
    """The life of the record of a reply card or a new-mail card, in seconds.

    It is the life of the card's ask row (``pending_ask.ask_ttl_seconds``,
    ``CHAT_ASK_TTL_HOURS``), and a margin. Before task 5642 the record lived
    3700 seconds, so a parked card that the member answered later found no
    record. A held card keeps ``held_card.RECORD_TTL_S``."""
    try:
        from orchestrator.pending_ask import ask_ttl_seconds

        return int(ask_ttl_seconds()) + _MARGIN_S
    except Exception:  # the settings could not be read: the default
        return _DEFAULT_TTL_S + _MARGIN_S


def _tenant_redis() -> Any:
    """The tenant Redis client. A seam, so a test passes a fake client."""
    from gateway.routes.email.automation import held_card as hc

    return hc._tenant_redis()


def _key(card_id: str) -> Any:
    from acb_common.tenant_redis import key

    return key(NAMESPACE, str(card_id))


def _org(user: UserContext) -> str:
    return str(getattr(user, "organization_id", None) or "")


def now_iso() -> str:
    """The time of a mark: UTC, to the second, with its offset."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _mark(state: str, at: str = "", provider_id: str = "") -> str:
    out: dict[str, str] = {"state": state, "at": at or now_iso()}
    if provider_id:
        out["id"] = provider_id[:200]
    return json.dumps(out)


async def claim(user: UserContext, card_id: str) -> bool:
    """Write the ``sending`` mark of *card_id* once (``SET NX``). True when
    this call wrote it. It RAISES on a fault of Redis, so the caller fails
    closed: with no mark, no act runs."""
    from acb_common.tenant_redis import organization_scope

    org = _org(user)
    if not org or not card_id:
        return False
    with organization_scope(org):
        done = await _tenant_redis().set(_key(card_id), _mark(SENDING), nx=True,
                                         ex=card_record_ttl_s())
    return bool(done)


async def settle(user: UserContext, card_id: str, state: str, *,
                 provider_id: str = "") -> str:
    """Write the end state of *card_id*. Returns the time of the mark, or ""
    on a fault. It never raises: the act is over when it runs, and a lost mark
    only costs the words of a second press.

    A ``sent`` mark logs the one line of a send: the card id and the provider
    id of the mail, and nothing else."""
    from acb_common.tenant_redis import organization_scope

    org = _org(user)
    if state not in STATES or not org or not card_id:
        return ""
    at = now_iso()
    if state == SENT:
        _log.info("email.card_sent", card_id=str(card_id), message_id=str(provider_id or ""))
    try:
        with organization_scope(org):
            await _tenant_redis().set(_key(card_id), _mark(state, at, provider_id),
                                      ex=card_record_ttl_s())
    except Exception as exc:  # the class only: a value never reaches a log
        _log.warning("email.card_mark_failed", error=type(exc).__name__)
        return ""
    return at


async def read(user: UserContext, card_id: str) -> dict[str, str] | None:
    """The mark of *card_id*: ``{"state", "at"}`` and maybe ``"id"``, or
    None. It RAISES on a fault of Redis, so a caller that acts on "no mark"
    fails closed."""
    from acb_common.tenant_redis import organization_scope

    org = _org(user)
    if not org or not card_id:
        return None
    with organization_scope(org):
        raw = await _tenant_redis().get(_key(card_id))
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        mark = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(mark, dict) or mark.get("state") not in STATES:
        return None
    return {k: str(v) for k, v in mark.items() if k in ("state", "at", "id")}


# ── The live mark of a plain card (task 6226, review P1) ─────────────────────
#
# A plain card that the member approved LIVE stores a bare ``APPROVE`` in its
# ask row, so ``pending_ask.answered_since`` and ``late_card._mail_key``
# cannot say which mail it sent. Its tool asks the gateway to write this mark
# just before the send: the digests of the mail key (``new_mail_card.
# mail_digests``), and no address, no subject and no text. The late act of an
# older plain card reads it (``late_card._refuse_live_plain``).

#: The Redis namespace of a live mark (``cc:<org>:email-card-live:<card id>``).
LIVE_NAMESPACE = "email-card-live"


def _live_key(card_id: str) -> Any:
    from acb_common.tenant_redis import key

    return key(LIVE_NAMESPACE, str(card_id))


async def note_live(user: UserContext, card_id: str, digests: dict[str, Any]) -> bool:
    """Write the live mark of *card_id*. True when written. A fault only logs:
    with no mark, the late act of an older card refuses (it fails closed)."""
    from acb_common.tenant_redis import organization_scope

    org = _org(user)
    if not org or not card_id:
        return False
    try:
        import asyncio

        from gateway.routes.email.transport.sent_mark import NOTE_TIMEOUT_S

        with organization_scope(org):
            # It runs before the tool's own live send, so a Redis that hangs
            # must not hold that send (review of a2d71d65, P2).
            await asyncio.wait_for(_tenant_redis().set(
                _live_key(card_id), json.dumps(digests), ex=card_record_ttl_s()),
                NOTE_TIMEOUT_S)
    except Exception as exc:  # the class only
        _log.warning("email.card_live_mark_failed", error=type(exc).__name__)
        return False
    return True


async def read_live(user: UserContext, card_id: str) -> dict[str, Any] | None:
    """The live mark of *card_id* (``{"subject", "people"}``), or None. It
    RAISES on a fault of Redis, so the caller fails closed."""
    from acb_common.tenant_redis import organization_scope

    org = _org(user)
    if not org or not card_id:
        return None
    with organization_scope(org):
        raw = await _tenant_redis().get(_live_key(card_id))
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str) or not raw:
        return None
    try:
        mark = json.loads(raw)
    except ValueError:
        return None
    if (not isinstance(mark, dict) or not isinstance(mark.get("subject"), str)
            or not isinstance(mark.get("people"), list)):
        return None
    return mark


def age_s(at: str) -> float:
    """Seconds since the ISO time *at*. A time that does not parse is old."""
    try:
        when = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return float("inf")
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return (datetime.now(UTC) - when).total_seconds()


def clock_utc(at: str) -> str:
    """``HH:MM UTC`` of an ISO time, for a text that the model reads. The
    browser shows the member's own clock from the ISO time."""
    try:
        when = datetime.fromisoformat(at)
    except (TypeError, ValueError):
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return when.astimezone(UTC).strftime("%H:%M UTC")
