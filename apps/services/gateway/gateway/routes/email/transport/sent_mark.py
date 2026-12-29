"""The sent-mail mark of a member: which mail went, as digests (task 6226).

A late Approve of a parked plain card (``late_card.act_parked_card``, §18.9.2)
must not send a mail that the member already sent another way: a newer card, a
draft, a scheduled send, the held rows card, another chat. No card row can say
that, because a row may hold a bare ``APPROVE``, may stay ``open`` when its
settle failed, and may live in another thread (review of 41961414).

So each outbound send of the email app writes this mark BEFORE its provider
call, while ``CHAT_LATE_PLAIN_SEND_ORGS`` or ``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS``
(task 5668: a parked forward card or draft card) names the org:

* ``transport/send.send_email`` (``POST /email/send``). The chat tool
  ``send_email``, ``new_mail_card.act_new_mail``, ``reply_card`` and
  ``held_card`` send through it.
* ``automation/drafting.send_draft_endpoint`` (``POST /email/drafts/send``).
  The chat tool ``send_draft``, ``send_later`` and ``held_card`` send
  through it.
* ``automation/send_later.schedule_draft`` (``POST /email/drafts/schedule``),
  at the time of the schedule, because the send comes later.
* ``transport/forward._send_forward`` (``POST /email/forward``). ``held_card``
  forwards through it.
* ``transport/send.send_plain_as_owner`` and ``send_plain_to_many_as_owner``
  (the CRM thank-you job and the email adapter of a team channel).

The key is ``cc:<org>:email-sent-mail:<member digest>:<subject digest>``, a
hash of one field per person of To, Cc and Bcc (its digest), whose value is
the time of the send. The digests follow ``new_mail_card.mail_digests``: the
subject without case and with one space, each address in lower case. The mark
holds no address, no subject and no text. It lives ``card_record_ttl_s()``.

A fault of the write never stops a live send: the send goes, and the gateway
logs ``email.sent_mark_failed`` with the class of the error only. The late
path then cannot know of that send. That is the one cost, and the other
fences of ``late_card`` still stand. With the flag off, no send path writes,
reads or imports anything here beyond the flag read.

Fence: ``tests/unit/test_late_plain_card_send.py``,
``tests/unit/test_late_plain_card_send_r8.py``.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from gateway.routes.email.core import _log

#: The hash of the sends of one member and one subject.
NAMESPACE = "email-sent-mail"
#: The one late send of one mail (``SET NX``): two late presses of two cards
#: of one mail never both send.
CLAIM_NAMESPACE = "email-late-claim"
#: The life of a late claim. It only needs to cover the race of two presses.
CLAIM_TTL_S = 900
#: The most that the write of a mark may take on a live send (review of
#: a2d71d65, P2). The pools of ``tenant_redis`` set no socket timeout, so a
#: Redis that hangs would hold each send. Past this limit the send goes on.
NOTE_TIMEOUT_S = 0.5
#: A send counts against a parked card when it went after the card was asked,
#: less this margin for the clocks of the gateway and of Postgres.
SINCE_MARGIN_S = 30


def _h(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def subject_digest(subject: str) -> str:
    return _h(" ".join(str(subject or "").split()).casefold())


def people_digests(addresses: Iterable[Any]) -> list[str]:
    return sorted({_h(str(a).strip().lower()) for a in addresses or () if str(a or "").strip()})


def _member(member: str) -> str:
    return _h(str(member or "").strip().lower())


def mark_on(org: str) -> bool:
    """``CHAT_LATE_PLAIN_SEND_ORGS`` or ``CHAT_LATE_FORWARD_DRAFT_SEND_ORGS``
    names *org*. A fault reads off. Each flag needs the mark: with one flag
    only, a late act that found no mark would send a mail a second time."""
    try:
        from acb_skills.reply_card import late_forward_draft_send_on, late_plain_send_on

        return bool(org) and (late_plain_send_on(org) or late_forward_draft_send_on(org))
    except Exception:
        return False


def _tenant_redis() -> Any:
    """The tenant Redis client. A seam, so a test passes a fake client."""
    from gateway.routes.email.automation import held_card as hc

    return hc._tenant_redis()


def _ttl_s() -> int:
    from gateway.routes.email.automation.card_sent import card_record_ttl_s

    return card_record_ttl_s()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


async def note_send(org: str, member: str, *, subject: str, to: Iterable[Any] = (),
                    cc: Iterable[Any] | None = (), bcc: Iterable[Any] | None = ()) -> bool:
    """Write the mark of one send of *member*, before its provider call. True
    when written. It never raises: a fault, or a write slower than
    :data:`NOTE_TIMEOUT_S`, logs ``email.sent_mark_failed`` with the error
    class, and the send goes on. With the flag off for *org*, it does nothing."""
    org = str(org or "")
    if not org or not str(member or "").strip() or not mark_on(org):
        return False
    people = people_digests([*(to or ()), *(cc or ()), *(bcc or ())])
    if not people:
        return False
    try:
        from acb_common.tenant_redis import key, organization_scope

        with organization_scope(org):
            k = key(NAMESPACE, _member(member), subject_digest(subject))
            at = _now()
            pipe = _tenant_redis().pipeline(transaction=True)
            pipe.hset(k, mapping={p: at for p in people})
            pipe.expire(k, _ttl_s())
            await asyncio.wait_for(pipe.execute(), NOTE_TIMEOUT_S)
    except Exception as exc:  # the class only: no address reaches a log
        _log.warning("email.sent_mark_failed", error=type(exc).__name__)
        return False
    return True


def _when(at: str) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(at))
    except (TypeError, ValueError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


async def sent_since(org: str, member: str, *, subject: str, people: Iterable[Any],
                     since: str) -> bool:
    """True when *member* sent a mail with *subject* to one of *people* at
    *since* or later (less :data:`SINCE_MARGIN_S`). A time that does not
    parse counts. It RAISES on a fault, so the caller fails closed."""
    from acb_common.tenant_redis import key, organization_scope

    start = _when(since)
    if start is None:
        raise ValueError("no time of the card")
    floor = start - timedelta(seconds=SINCE_MARGIN_S)
    with organization_scope(org):
        raw = await _tenant_redis().hgetall(
            key(NAMESPACE, _member(member), subject_digest(subject)))
    marks = {(k.decode() if isinstance(k, bytes) else str(k)):
             (v.decode() if isinstance(v, bytes) else str(v)) for k, v in (raw or {}).items()}
    for p in people_digests(people):
        if p in marks:
            when = _when(marks[p])
            if when is None or when >= floor:
                return True
    return False


async def claim_late(org: str, member: str, *, subject: str, people: Iterable[Any],
                     card_id: str, since: str) -> bool:
    """Take the one late send of this mail for the card *card_id*, asked at
    *since*. True when this call took it. It RAISES on a fault.

    The claim covers the race window only (review of a2d71d65, P1). Its value
    holds the time of the claim and the card id, and it lives
    :data:`CLAIM_TTL_S`. A claim older than the floor of this card (*since*
    less :data:`SINCE_MARGIN_S`, as :func:`sent_since` reads) is no claim:
    this call takes it over in one atomic step (``replace_if``). So a mail
    that went late on Monday never locks the card of Tuesday out, and a late
    act that took the claim and then failed locks out no later card."""
    from acb_common.tenant_redis import key, organization_scope

    start = _when(since)
    if start is None:
        raise ValueError("no time of the card")
    floor = start - timedelta(seconds=SINCE_MARGIN_S)
    mail = _h("|".join(people_digests(people)))
    value = json.dumps({"at": _now(), "card": str(card_id)})
    with organization_scope(org):
        r = _tenant_redis()
        k = key(CLAIM_NAMESPACE, _member(member), subject_digest(subject), mail)
        if await r.set(k, value, nx=True, ex=CLAIM_TTL_S):
            return True
        raw = await r.get(k)
        if raw is None:  # it ended between the two calls: one more try
            return bool(await r.set(k, value, nx=True, ex=CLAIM_TTL_S))
        held = raw.decode() if isinstance(raw, bytes) else str(raw)
        try:
            when = _when(json.loads(held).get("at"))
        except (ValueError, AttributeError):
            when = None
        if when is not None and when >= floor:
            return False  # a claim of this race window
        return bool(await r.replace_if(k, held, value, CLAIM_TTL_S))
