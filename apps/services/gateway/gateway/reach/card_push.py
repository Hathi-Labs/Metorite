"""The web push of an interrupt card of My Day (NDG-5, task 7007).

Spec: ``project-docs/specs/proactive_reach.md`` §19.1 and §19.6.

The Reach loop sends the interrupt cards on WhatsApp. This module gives the
same cards the web push channel. A question of an agent, a decision, an
assignment and a mention have a push of their own (``interrupt_push.py``), so
an org with that push on gets no second one from here.

**One pass for each member** (:func:`member_pass`). It reads the feed once as
the member, plans one ``web_push`` row for each new card, and sends the rows
that are due. The cards come from ``loop.interrupt_cards``, the one body of both
channels.

**The outbox is the memory.** The key is ``card:<digest of the member and
plan.pair>``, under the UNIQUE of ``(organization_id, dedupe_key)``. So one
reason of one card plans one row, for ever, and no second log exists. The first
pass of a member writes each open card as ``skipped`` with ``baseline``, so an old
card sends nothing. A pass after a gap of :data:`GAP` does the same, such as after
the flag was off. A source that cut its rows can show an old card later, so there
an email or an approval from before the first pass is ``baseline`` too. Such a source
shows its oldest rows first, so a new item behind them sends no push until they close.

**The send reads the item again.** A row that waited goes out only when the feed
of THIS pass still holds its card. A closed item, a card that the member put
aside or saw, and a lost grant send nothing. A feed that a source did not answer
plans nothing and sends nothing, and a later pass tries again.

**One push for all that waits** (:func:`read_facts`). The claim of one row takes
the other rows of the member with it. So three cards are one push, and it counts
once. One item opens through ``/open`` (``item_link.py``), which opens its chat.
Several open My Day.

**The rules are the shared ones.** The outbox kind is ``interrupt``, so the cap
(``push_channel.cap_of``) counts these rows beside the pushes of the bell. Quiet
hours and the settings of the member are those of ``push_channel``. A card that
comes in quiet hours, or past the cap, sends nothing later, and My Day holds it.
No second interrupt push goes within ``loop.BATCH_WINDOW`` of the last one: the
row waits, and the next pass joins what came in between. An email that a
"Notify me" rule already pushed sends no second push. A row ends
``push_message.INTERRUPT_TTL_S`` after its plan.

**The pause** holds each row (``pause.py``), and its end counts the cards that
still wait (:func:`look`). The alert before each block that the member asked for
still comes, so its key starts :data:`ASK_PREFIX`.

**A loop of its own.** A feed read can take seconds, and a reminder must reach
its send inside 90 s (``reminders/loop.py``). So these rows never ride in the
send phase of the reminders (``outbox._PLANNED_PUSHES_SQL``). A member is read
once in :data:`READ_EVERY_S` at most, by a Redis mark that one worker wins. A tick
that ran out of time goes on with the next member in the next tick, so each member
gets a turn. With Redis down, no member is read, and My Day still holds each card.
The feed read is background work (``db.mark_background``), so it leaves the
connections of the members free. The claim and the send are not: a wait for a slot
after the push went would send it again.

**Dark by default.** ``REACH_CARD_PUSH_ORGS`` is empty. It opens both steps with
``push_channel.push_on()``. With it empty, a tick runs no statement. The org
comes from the loop and the member from the rows of ``push_subscriptions``,
never from input (R5). The outbox holds no title.

Fences: ``tests/unit/test_reach_card_push.py`` (pure) and
``tests/unit/test_reach_card_push_r8.py`` (a real Postgres, FORCE RLS).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger, tenant_redis
from acb_common.db import (
    bind_tenant,
    current_tenant,
    mark_background,
    release_tenant,
    tenant_session,
)
from acb_common.tenant_redis import key, organization_scope

from gateway.reach import classes, exceptions, flags, outbox, push_message, settings

_log = get_logger("reach.card_push")

KIND = push_message.INTERRUPT
#: The fixed outbox body. No title goes in the outbox.
BODY = KIND
#: The start of each key. ``outbox`` reads the same literal.
KEY_PREFIX = "card:"
#: The alert before each block that the member asked for. No pause holds it.
ASK_PREFIX = "card:ask:"

TICK_SECONDS = 60.0
#: One member's feed is read once in this many seconds, at most.
READ_EVERY_S = 170
#: The members of one org that are read at the same time.
PARALLEL = 2
#: After this long with no pass, the open cards are old: a new ``baseline``.
GAP = timedelta(days=2)
#: The kinds whose ``at`` is the time that the item came (:func:`_from_before`).
_DATED_KINDS = frozenset({"approval", "needs_reply"})
#: Seconds that one read of the feed may take.
READ_TIMEOUT_S = 30.0
#: The same for the end of a pause, which runs in the send phase of the reminders.
LOOK_TIMEOUT_S = 8.0
#: No member starts later than this in one tick.
TICK_BUDGET_S = 45.0
REDIS_TIMEOUT_S = 0.25
STOP_GRACE_SECONDS = 30.0

#: The cards that may push now, by outbox key, in the order of My Day.
Cards = dict[str, dict[str, Any]]

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()
#: Each tick starts at the next org, so a full org starves no other.
_turn = 0
#: The last member that each org read. The next tick goes on after them.
_last_member: dict[str, str] = {}


def allowed(organization_id: str | None) -> bool:
    """The gate of both steps. The org flag comes first."""
    from gateway.reach import push_channel

    return flags.card_push_allowed(organization_id) and push_channel.push_on()


def is_card(row_key: str) -> bool:
    """True for the outbox key of a card push."""
    return row_key.startswith(KEY_PREFIX)


def is_ask(row_key: str) -> bool:
    """True for the alert before each block that the member asked for."""
    return row_key.startswith(ASK_PREFIX)


def dedupe_key(member: str, card: dict[str, Any]) -> str:
    """One key for one member, one card and one reason (``plan.pair``)."""
    from gateway.reach import plan

    raw = "\0".join((member, *plan.pair(card)))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
    asked = card.get(exceptions.RULE_KEY) == exceptions.ASKED_RULE
    return f"{ASK_PREFIX if asked else KEY_PREFIX}{digest}"


def start_key(member: str) -> str:
    """The key of the row that says that the first pass of *member* ran."""
    return f"{KEY_PREFIX}start:{member}"


def why_not(card: dict[str, Any], mine: settings.Settings, org: str | None) -> str | None:
    """Why *card* sends no push to a member with the settings *mine*, or None."""
    from gateway.push import flags as push_flags
    from gateway.reach.interrupt_push import CARD_KIND

    kind = classes.reach_kind(card)
    if not (mine.app(kind) and mine.app(str(card.get("kind") or ""))):
        return "turned_off"
    if kind in CARD_KIND.values() and push_flags.interrupts_allowed(org):
        return "bell"
    return "seen" if settings.already_seen(card) else None


# ── The read ────────────────────────────────────────────────────────────────


async def _in_own_task[T](work: Callable[[], Awaitable[T]], timeout: float) -> T:
    """*work* in a task of its own, because ``member_context`` binds a tenant
    and never releases it."""

    async def run() -> T:
        return await work()

    return await asyncio.wait_for(asyncio.get_running_loop().create_task(run()), timeout)


async def _read(org: str, member: str, now: datetime) -> tuple[Any, Cards] | str:
    """The feed of *member* as the member, and the cards that may push. Or the
    reason that the read gave nothing."""
    from gateway.reach import loop

    user = await loop.resolve(org, member)
    if isinstance(user, str):
        return user
    snap = await loop.snapshot(org, user, now)
    if not snap.complete:
        _log.info("reach.card_push.read_incomplete", sources=list(snap.unread))
        return "incomplete"
    found = await loop.interrupt_cards(org, member, snap, set())
    return snap, {dedupe_key(member, c): c for c in found}


async def look(org: str, outbox_id: str, now: datetime) -> Cards | None:
    """The cards of the member whose pause ended, for ``pause.end_batch``. None
    when no card row waits there, or when the read failed: an item that nobody
    could read still counts."""
    if not allowed(org):
        return None
    member = await outbox.held_card_member(org, outbox_id)
    if member is None:
        return None
    try:
        got = await _in_own_task(lambda: _read(org, member, now), LOOK_TIMEOUT_S)
    except Exception as exc:
        _log.warning("reach.card_push.look_failed", error=type(exc).__name__)
        return None
    if isinstance(got, str):
        # A member who left sees nothing any more. Another reason is a failed read.
        return {} if got in ("departed", "other_org") else None
    return got[1]


def still(row: outbox.PushRow, cards: Cards | None, mine: settings.Settings) -> str | None:
    """Why the item of a held row no longer waits, or None when it does."""
    org = current_tenant()
    if not allowed(org):
        return "off"
    if cards is None:
        return None
    return _live(row, cards, mine, org)[1]


def _live(row: outbox.PushRow, cards: Cards, mine: settings.Settings,
          org: str | None) -> tuple[list[dict[str, Any]], str | None]:
    """The cards of *row* that may go, and the reason when none may. A row that
    an earlier claim joined holds the ids of several items."""
    # One id is the card of the row itself, and its key says which reason.
    ids = row.signal_ids if len(row.signal_ids) > 1 else ()
    own = [c for k, c in cards.items() if k == row.key or str(c["signal_id"]) in ids]
    reasons = [why_not(c, mine, org) for c in own]
    live = [c for c, why in zip(own, reasons, strict=True) if why is None]
    return live, None if live else next(iter(reasons), "closed")


# ── The plan ────────────────────────────────────────────────────────────────


def _from_before(card: dict[str, Any], snap: Any, began: datetime) -> bool:
    """True for a card that its source held back at the first pass: the source cut
    its rows, and the item came before that pass. Only for the kinds whose ``at`` is
    when the item came. The ``at`` of a task is its due date, and a new mention folds
    under that task."""
    from gateway.reach.plan import _instant

    kind = str(card.get("kind") or "")
    if kind not in _DATED_KINDS or classes.reach_kind(card) != kind:
        return False
    if str(card.get("source") or card.get("app") or "") not in snap.capped:
        return False
    at = _instant(card.get("at"))
    return at is not None and at < began


async def _plan(org: str, member: str, snap: Any, cards: Cards) -> str | int:
    """One row for each new card. Answers how many, or ``baseline`` for the first
    pass. The lock of the member makes two workers plan in turn."""
    start, today = start_key(member), snap.local_date
    async with tenant_session(org) as db:
        await outbox.lock_member(db, member)
        known = await outbox.known_keys(db, list(cards))
        new = {k: c for k, c in cards.items() if k not in known}
        began = await outbox.card_start(db, start)
        first = began is None or began[1] is None or today - began[1] > GAP
        if began is None:
            await outbox.note_push(db, member, kind=KIND, signal_ids=[], key=start, body=BODY,
                                   reason="baseline", local_date=today)
        elif began[1] != today:
            await outbox.touch_card_start(db, start, today, fresh=first)
        for row_key, card in new.items():
            ids = [str(card["signal_id"])]
            if began is None or first or _from_before(card, snap, began[0]):
                await outbox.note_push(db, member, kind=KIND, signal_ids=ids, key=row_key,
                                       body=BODY, reason="baseline", local_date=today)
            else:
                await outbox.plan_push(db, member, kind=KIND, signal_ids=ids, key=row_key,
                                       body=BODY, local_date=today)
    return "baseline" if first else len(new)


def _mail_of(card: dict[str, Any]) -> str | None:
    """The item of ``mail_push`` for the newest email of *card*, or None."""
    found = (card.get("facts") or {}).get("message_id")
    return f"email:{found}" if found else None


async def unmailed(db: Any, member: str, cards: Cards) -> Cards:
    """*cards* without the emails that a rule already pushed to *member*."""
    mailed = await outbox.mailed_signals(
        db, member, [m for c in cards.values() if (m := _mail_of(c))])
    return {k: c for k, c in cards.items() if _mail_of(c) not in mailed}


# ── The claim ───────────────────────────────────────────────────────────────


async def read_facts(db: Any, row: outbox.PushRow, now: datetime,
                     mine: settings.Settings, cards: Cards | None) -> Any:
    """The claim read of one card row, on the claim's own session, under the lock
    of the member. The caller checked the pause, quiet hours and the cap.

    It joins each other row of the member that is due, and closes it in the same
    transaction. So two workers never send one card twice."""
    from gateway.reach import pause
    from gateway.reach.loop import BATCH_WINDOW
    from gateway.reach.push_channel import Facts, reader_of

    org = current_tenant()
    if not allowed(org):
        return Facts("off")
    if row.total_s > push_message.ttl_of(KIND):
        return Facts("expired")
    if cards is None:  # no pass holds the feed now
        return Facts(outbox.WAITS)
    live, why = _live(row, cards, mine, org)
    if not live:
        return Facts(why)
    waiting = await outbox.waiting_cards(db, row.member, row.id)
    mailed = await outbox.mailed_signals(db, row.member, [
        m for c in (*live, *(cards[k] for _, k in waiting if k in cards)) if (m := _mail_of(c))])
    live = [c for c in live if _mail_of(c) not in mailed]
    if not live:
        return Facts("mail")
    until = await outbox.window_ends(db, row.member, BATCH_WINDOW, self_id=row.id)
    if until is not None:
        await outbox.wait_push(db, row.id, until)
        return Facts(outbox.WAITS)
    held = await pause.paused_until(db, row.member, now) is not None
    others = {k: i for i, k in waiting
              if k in cards and why_not(cards[k], mine, org) is None
              and _mail_of(cards[k]) not in mailed
              and not (held and not is_ask(k))}
    own = {str(c["signal_id"]) for c in live}
    # The order of the feed, so the push names the first card of My Day.
    go = [c for k, c in cards.items() if k in others or str(c["signal_id"]) in own]
    if others:
        # The ids only grow. A send that fails then finds each joined item again.
        ids = dict.fromkeys((*row.signal_ids, *(str(c["signal_id"]) for c in go)))
        await outbox.join_pushes(db, row.id, list(ids), list(others.values()))
    org_name, hide = await reader_of(db, row.member)
    message = push_message.build_cards(
        go, now=now, org_name=org_name, hide_details=hide or mine.hide, org_id=org,
        tag=row.id)
    return Facts(None, org_name=org_name, hide=hide, message=message)


# ── The pass ────────────────────────────────────────────────────────────────


async def member_pass(org: str, member: str, now: datetime | None = None) -> str:
    """One member: read, plan, send. Answers what it did, for the log."""
    from gateway.reach import push_channel

    at = now or datetime.now(UTC)
    async def read() -> tuple[Any, Cards] | str:
        mark_background()  # it ends with the task of this read
        return await _read(org, member, at)

    got = await _in_own_task(read, READ_TIMEOUT_S)
    if isinstance(got, str):
        return got
    snap, cards = got
    planned = await _plan(org, member, snap, cards)
    if planned == "baseline":
        return "baseline"
    did = []
    # No timeout here: the sender bounds itself, and a cut would leave a claim.
    for outbox_id in await outbox.due_cards(org, member):
        if _stopping.is_set():
            break
        did.append(await push_channel.send_one(org, outbox_id, at, cards))
    return ",".join(did) or "nothing"


async def _turn_of(org: str, member: str) -> bool:
    """True when this worker may read *member* now. It writes the mark."""
    try:
        with organization_scope(org):
            return bool(await asyncio.wait_for(
                tenant_redis.get_tenant_redis().set(
                    key("reach", "card_read", member), "1", nx=True, ex=READ_EVERY_S),
                REDIS_TIMEOUT_S))
    except Exception as exc:
        _log.warning("reach.card_push.mark_failed", error=type(exc).__name__)
        return False


async def run_org(org: str, over: Callable[[], bool], now: datetime | None = None) -> dict[str, str]:
    """Each member of *org* with a push device whose turn it is."""
    from gateway.push import store

    await outbox.expire_cards(org)
    members = await store.members_with_device(org)
    last = _last_member.get(org, "")
    members = [m for m in members if m > last] + [m for m in members if m <= last]
    left = 0
    gate = asyncio.Semaphore(PARALLEL)
    done: dict[str, str] = {}

    async def one(member: str) -> None:
        nonlocal left
        async with gate:
            if over():
                left += 1
                return
            if not await _turn_of(org, member):
                return
            _last_member[org] = member
            try:
                done[member] = await member_pass(org, member, now)
            except Exception as exc:  # one member must not stop the others
                _log.warning("reach.card_push.member_failed", error=type(exc).__name__)
                done[member] = "failed"

    await asyncio.gather(*(one(m) for m in members))
    if left:
        _log.info("reach.card_push.tick_over", left=left, read=len(done))
    return done


async def run_tick(now: datetime | None = None) -> dict[str, dict[str, str]]:
    """One pass over each allowed org. With no org on the flag, no statement runs."""
    global _turn
    from gateway.reach import push_channel
    from gateway.reminders.loop import _orgs

    if not flags.card_push_orgs() or not push_channel.push_on():
        return {}
    orgs = [o for o in await _orgs() if flags.card_push_allowed(o)]
    if not orgs:
        return {}
    first = _turn % len(orgs)
    _turn += 1
    deadline = time.monotonic() + TICK_BUDGET_S

    def over() -> bool:
        return _stopping.is_set() or time.monotonic() >= deadline

    out: dict[str, dict[str, str]] = {}
    for org in orgs[first:] + orgs[:first]:
        if over():
            break
        token = bind_tenant(org)
        try:
            out[org] = await run_org(org, over, now)
        except Exception as exc:
            _log.warning("reach.card_push.org_failed", error=type(exc).__name__)
        finally:
            release_tenant(token)
    return out


# ── The loop ────────────────────────────────────────────────────────────────


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one bad tick never ends the loop
            _log.warning("reach.card_push.loop_error", error=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=TICK_SECONDS)


async def start_card_push_loop() -> bool:
    """Start the loop when web push and the reminders are on. Idempotent. The org
    flag is read on each tick, so a flip needs no restart."""
    global _task
    from gateway.reach import push_channel

    if not push_channel.push_on():
        _log.info("reach.card_push.disabled")
        return False
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="reach-card-push")
    _log.info("reach.card_push.started", tick_secs=TICK_SECONDS)
    return True


async def stop_card_push_loop() -> None:
    """Stop the loop and wait for a tick in progress. Safe when it never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for left in pending:
        left.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await left
