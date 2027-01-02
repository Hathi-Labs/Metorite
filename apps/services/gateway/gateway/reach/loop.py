"""The Reach loop (WS-59 RE-1a, ``proactive_reach.md`` §7.2 and §7.3).

Every 60 seconds, for each member of ``REACH_MEMBERS``, the loop runs one member
pass in each org that ``REACH_ORGS`` names. With ``*``, that is the member's own org:

1. **Who.** ``member_context`` resolves the member, as the WhatsApp run does.
   A member whose home org is not this org is skipped (``other_org``), and so
   is one who left it (``my_day_loop.departed``).
2. **What.** ``feed.feed_cards``: the member's My Day cards after the state
   join. There is no second compute path.
3. **The first run** logs every card as ``baseline`` and sends nothing. So
   switching Reach on does not send a day of old cards at once.
4. **The window.** The pass reads the member's link and 24-hour window once
   (RE-2a). Meta allows free text only while the window is open.
   A linked member with no yes to nudges gets none (WN-1, §20.3). The pass then
   sends no brief. It logs the new interrupts and the rule requests
   ``skipped``, so a yes of a later day does not release them all at once. Only
   the member's own requests go on.
5. **The brief**, once for each local date, at any hour of a working day.
   Window open: free text, and the cards it names that would interrupt are
   logged ``deferred``. Window closed: the brief template in the first 3
   hours of the day, when one is set. Else the brief is HELD, and it goes on
   the first pass of the day with the window open. After a template brief,
   the full brief follows once as free text when the window opens.
6. **The interrupts.** The new cards of class ``interrupt`` go out in ONE
   message. Window closed: the needs-you template, when one is set. Else
   they are HELD: nothing is planned or logged, so the first pass with the
   window open sends them. In quiet hours they are logged ``quiet``. Over
   the daily cap they are logged ``capped``. Neither sends.
   A member with no link is not held: the pass plans, and the channel skips
   with ``no_link``, as before.
7. **The requests** of "Tell me on WhatsApp" (RE-5, §11.3). Each open
   request is a card of kind ``notify_me``, never baselined. An expired one
   is logged ``expired``. The member's own request ignores the cap and quiet
   hours. A rule's ``urgent`` request ignores quiet hours and may use one
   send past the cap. A rule's ``normal`` request keeps both. A request that
   may not go now WAITS: nothing is logged, so a later pass sends it before
   it expires. A closed window holds every request, because no template
   fits one. A pass that sent a brief sends no request: one message for
   each pass. The requests ride in the message of the interrupts, and a
   message of only the member's own requests is kind ``request``, which the
   cap does not count. In quiet hours an urgent request goes only when no
   urgent message went today. Its key starts ``urgent:``, so the outbox
   counts it (review of RE-5, P2-1).
8. **The batch window** (D-RE-4). A message of interrupts or of requests
   that the member did not ask for now goes only when no such message went
   in the last 15 minutes. The cards wait, unlogged. The member's own
   request does not wait.
9. **A pause** (NDG-6, §19.4) holds the brief and the interrupts, unlogged.
   The requests still go.
10. **A failed send** logs no request. The request stays open until it
   expires, and its key holds a 10-minute bucket, so the send retries at
   most once in 10 minutes. A sent request is logged and never goes again.

**Dark by default.** ``REACH_ENABLED`` is off, and :func:`start_reach_loop`
then starts no task. The org list and the member list are empty by default,
and empty allows nobody.

**No new unbound read.** The loop takes its orgs from ``REACH_ORGS``. With
``*`` it asks ``acb_auth.access.resolve_identity`` for the org of each member of
``REACH_MEMBERS``, as the sign-in does. So it adds no tenant-discovery site. Every statement runs in ``tenant_session(org)``.

**The ledger** (WS-BRIEF AUTO-2, ``docs/job_queue.md`` §9). With
``UNATTENDED_LEDGER`` on, each brief send commits a row of
``gateway.jobs.unattended`` before the send. Its slot is the outbox key of the
brief, so the two keys agree. A brief that a crash cut turns ``unknown`` and
is never sent again. A brief that reached no send, such as an empty one,
gives its slot back. A member pass that times out or fails counts one failure
in an incident of job ``reach.member``. With the switch off, nothing changes.

Every failure logs and never raises out of the tick. Fences:
``tests/unit/test_reach_loop.py`` (hermetic), ``tests/unit/test_reach_r8.py``
and ``tests/unit/test_unattended_ledger.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any

from acb_common import get_logger

from gateway.brief import flags as brief_flags
from gateway.jobs import unattended
from gateway.reach import consent, exceptions, flags, outbox, pause, plan, requests, settings
from gateway.reach import whatsapp as channel

_log = get_logger("reach.loop")

TICK_SECONDS = 60.0
MEMBER_TIMEOUT_S = 45.0
STOP_GRACE_SECONDS = 30.0
#: The most "Tell me on WhatsApp" requests in one message (§9.2: 3 items).
MAX_REQUESTS = 3
#: A message that the member did not ask for now waits this long after the
#: last one (D-RE-4). So a backlog does not use the whole cap in minutes.
BATCH_WINDOW = timedelta(minutes=15)
#: A message that carries a request may retry a failed send once in this
#: many seconds: its outbox key holds the bucket (review of RE-5, P2-3).
RETRY_BUCKET_SECONDS = 600
#: The key prefix of a message that used the urgent allowance.
URGENT_PREFIX = "urgent:"
#: The one row a first run writes when the member has no card, so the next
#: run is not a first run too.
BASELINE_MARK = ("reach:baseline", "0")
#: The ledger job of a brief send, and of a member pass (AUTO-2).
BRIEF_JOB = "reach.brief"
MEMBER_JOB = "reach.member"

#: The attempt mark of one ledgered brief send (AUTO-2). ``_send_now`` sets
#: it just before ``channel.deliver``. A send that ends with no mark reached
#: no provider, so its ledger slot goes back (``unattended.release``).
_attempt: contextvars.ContextVar[list[bool] | None] = contextvars.ContextVar(
    "reach_attempt", default=None)

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


def app_url() -> str:
    """The app's address for the My Day link: the WhatsApp channel's own."""
    from gateway.routes.whatsapp_channel.views import APP_URL

    return APP_URL


@dataclass(frozen=True)
class Snapshot:
    """One member's cards and day, read once for a pass."""

    cards: list[dict[str, Any]]
    now: datetime
    day: Any
    working_day: bool
    #: False when a provider failed or the state join failed. Then a dismissed
    #: card reads as new and a missing card reads as gone, so nothing may be
    #: planned or logged from this read (review of RE-1a, P2). A source that
    #: read a part of its rows (``FeedRun.partial``) can miss a card too.
    complete: bool = True
    #: The kinds that the member's learner lowered by one class (LOOP-5,
    #: ``proactive_loop.md`` §7.3 L6): ``state.Applied.lowered``. Empty with
    #: ``MY_DAY_LEARN_ORGS`` off for the org, or after a learned fault (L7).
    lowered: frozenset[str] = frozenset()
    #: ``working_day`` for the quiet hours, when they read another date (WN-2).
    quiet_day: bool | None = None
    #: The feed sources whose cards are a floor: the feed cut the read, so
    #: more records exist than the cards show (``brief.gather``, BR-4c).
    capped: frozenset[str] = frozenset()
    #: Why ``complete`` is False: the feed sources that failed or that read a
    #: part of their rows, and ``state`` for the state join. For the log only.
    unread: tuple[str, ...] = ()

    @property
    def local_date(self) -> date:
        return self.day.feed_day(self.now)


async def snapshot(org: str, user: Any, now: datetime | None = None) -> Snapshot:
    """The cards of the feed, the member's day, and if today is a working day."""
    from gateway.my_day_loop import _read_day
    from gateway.routes.shell import feed

    run = await feed.feed_cards(user, now)
    day = run.joined.day or await _read_day(org, user)
    working = await feed._working_day(user, day.feed_day(run.now))
    complete = bool(run.joined.ok) and not run.partial and not any(
        v not in ("ok", "absent") for v in run.sources.values())
    # WAIT-2: a long fault must be findable, so the log names each source.
    unread = tuple(sorted(
        {key for key, v in run.sources.items() if v not in ("ok", "absent")}
        | {key for key, found in run.found.items() if found.partial}
        | (set() if run.joined.ok else {"state"})))
    # A source is cut when it says so, or when its total is above its rows:
    # the mail count past the cap sets the total and not ``capped``.
    capped = frozenset(run.capped) | frozenset(
        key for key, found in run.found.items() if found.total > len(found.rows))
    return Snapshot(list(run.cards), run.now, day, working, complete,
                    lowered=frozenset(run.joined.lowered), capped=capped, unread=unread)


async def resolve(org: str, member: str) -> Any | str:
    """The member's ``UserContext``, or the reason the pass skips them."""
    from acb_auth.deps import member_context

    from gateway.my_day_loop import IdentityReadFailed, departed

    try:
        gone = await departed(org, member)
    except IdentityReadFailed:
        return "identity_failed"
    if gone is not None:
        return "other_org" if gone == "other_org" else "departed"
    user = await member_context(member)
    if str(getattr(user, "organization_id", None) or "") != org:
        _log.warning("reach.member_other_org")
        return "other_org"
    return user


# ── The sends ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Template:
    """A template send: its name and its body parameters."""

    name: str
    params: list[str]


async def _send(org: str, member: str, *, kind: str, cards: list[dict[str, Any]],
                key: str, body: str, local_date: date | None,
                template: Template | None = None,
                reach: tuple[str | None, bool] | None = None,
                record: str | None = None, own_act: bool = False,
                mine: settings.Settings | None = None,
                shown: list[dict[str, Any]] | None = None,
                named: list[dict[str, Any]] | None = None) -> str:
    """Plan one message, send it, and close its row. Answers the outcome.

    Shielded: the member timeout must not cut between the send and the log,
    or the row stays planned and the items go out again in a later batch.
    *record* is what the member's thread records, when it is not *body*.
    *own_act* is True when the member asked for this message now (WN-1). *mine*
    holds the settings that the caller planned with. When the member changed one
    since, nothing goes and nothing is logged, so the next pass plans again (WN-2).
    *shown* is the part of *cards* that the text names, when it is not all of them.
    *named* holds the interrupts that a free-text brief takes the place of. They are
    logged here, so the member timeout cannot send them as a second message (WN-10b)."""
    return await asyncio.shield(_send_now(org, member, kind=kind, cards=cards, key=key,
                                          body=body, local_date=local_date,
                                          template=template, reach=reach,
                                          record=record, own_act=own_act, mine=mine,
                                          shown=shown, named=named))


async def _send_now(org: str, member: str, *, kind: str, cards: list[dict[str, Any]],
                    key: str, body: str, local_date: date | None,
                    template: Template | None,
                    reach: tuple[str | None, bool] | None,
                    record: str | None = None, own_act: bool = False,
                    mine: settings.Settings | None = None,
                    shown: list[dict[str, Any]] | None = None,
                    named: list[dict[str, Any]] | None = None) -> str:
    if mine is not None and await settings.of(org, member) != mine:
        _log.info("reach.settings_changed", kind=kind)
        return "settings_changed"
    outbox_id = await outbox.plan(org, member, kind=kind,
                                  signal_ids=[c["signal_id"] for c in cards],
                                  key=key, body=body, local_date=local_date,
                                  cards=plan.stored_cards(cards if shown is None else shown)
                                  if kind == "interrupt" else None)
    if outbox_id is None:
        return "duplicate"
    mark = _attempt.get()
    if mark is not None:
        mark.append(True)  # from here, the provider may have the message
    got = await channel.deliver(org, member, kind=kind, body=body, outbox_id=outbox_id,
                                template=template.name if template else None,
                                template_params=template.params if template else None,
                                reach=reach, record=record, own_act=own_act)
    await outbox.finish(org, outbox_id, state=got.state, regime=got.regime,
                        reason=got.reason, provider_message_id=got.provider_message_id)
    if named and got.state == "sent":
        # Not for an unsure send: a brief that got lost must not hide an urgent card.
        try:
            await outbox.log(org, member, map(plan.entry, named), "deferred")
        except Exception as exc:  # the brief went, so its run did not fail
            _log.warning("reach.defer_failed", error_class=type(exc).__name__)
    outcome = "sent" if got.state == "sent" else "skipped"
    if kind in ("interrupt", "request") and not (template is not None and got.state != "sent"):
        # A template that Meta refused logs nothing: the cards stay held, and
        # the first open window sends them as free text. Its key ends in
        # ":tpl", so that free text is a new row (review of RE-2a, P2).
        logs = cards
        if got.reason in ("send_retry", "number_not_ready", "day_limit", "link_changed"):
            # A request stays open until it expires, and its key's bucket
            # lets a later pass try again (review of RE-5, P2-3). Only a send
            # that surely did not reach Meta, or a 429, is tried again. A
            # timeout may have delivered, so it is logged and never resent.
            # The number of a company that is down, or at its limit of the day,
            # sent nothing either (WN-10), and so did a link that changed (WN-12).
            logs = [c for c in cards if not plan.is_request(c)]
        elif got.reason in ("no_consent", "read_failed"):
            # A STOP came between the plan and the send, or the read of the yes
            # failed. The member's own request stays open, and the next pass
            # decides on it alone (WN-1). The other items close, and My Day
            # still shows them. An interrupt cannot try again: its outbox key
            # has no time in it, so the same cards would be a duplicate.
            logs = [c for c in cards if not plan.is_self_request(c)]
        await outbox.log(org, member, map(plan.entry, logs), outcome, outbox_id)
    _log.info("reach.message", kind=kind, state=got.state, reason=got.reason,
              items=len(cards))
    return got.state if got.reason is None else f"{got.state}:{got.reason}"


async def first_name(org: str, member: str) -> str:
    """The name a template greets. Read only when a template goes out."""
    return plan.first_name(await channel.display_name(org, member), member)


async def send_brief(org: str, member: str, snap: Snapshot, *, key: str,
                     template: str | None = None,
                     reach: tuple[str | None, bool] | None = None,
                     record_empty: bool = False, own_act: bool = False,
                     mine: settings.Settings = settings.DEFAULT,
                     on: date | None = None,
                     named: list[dict[str, Any]] | None = None) -> str:
    """Compose and send one brief. Answers what happened.

    *template* is the brief template the channel uses when the window is
    closed. ``POST /reach/brief`` passes the setting. The loop passes it only
    when it chose the template itself. *own_act* is True for ``POST
    /reach/brief`` only, and the loop never sets it (WN-1). Only the cards that may go on
    WhatsApp are in it (``plan.on_whatsapp``, D114.7), and only the groups that
    the settings *mine* let through (WN-2). *on* is the local date of the brief.
    *named* is as in :func:`_send`."""
    day = on or snap.local_date
    cards = [c for c in plan.on_whatsapp(snap.cards) if mine.whatsapp(c)]
    body = plan.compose_brief(cards, app_url(), day, now=snap.now, hide=mine.hide,
                              org=flags.link_org(org))
    if body is None:
        if record_empty:
            # The day's brief had nothing to say. A row says so, or the first
            # card of the afternoon would arrive as a "Your day" brief, past
            # the cap (review of RE-2a, P1).
            row = await outbox.plan(org, member, kind="brief", signal_ids=[], key=key,
                                    body="", local_date=day)
            if row is not None:
                await outbox.finish(org, row, state="skipped", reason="empty")
        return "empty"
    sends = None
    if template:
        name = await first_name(org, member)
        sends = Template(template, plan.brief_params(name, cards, day, snap.now,
                                                     hide=mine.hide))
    return await _send(org, member, kind="brief", cards=plan.brief_items(cards),
                       key=key, body=body, local_date=day,
                       template=sends, reach=reach, own_act=own_act, mine=mine,
                       named=named)


def brief_outcome(got: str) -> tuple[str, str | None]:
    """The ledger state of a brief send, and its error class.

    ``send_unsure`` is a timeout or a 5xx, after which Meta may have the
    message, so the run is ``unknown``. Another failure is ``failed``. A skip
    ran, so it is ``ok``. A brief that reached no send never comes here: its
    slot goes back (:func:`_ledgered_now`)."""
    state, _, reason = got.partition(":")
    if state != "failed":
        return "ok", None
    if reason == "send_unsure":
        return "unknown", reason
    return "failed", reason or "Error"


async def _ledgered(org: str, slot: str, snap: Snapshot,
                    send: Callable[[], Awaitable[str]]) -> str:
    """Run one brief send under the ledger (AUTO-2). Answers what *send*
    answered, or ``already`` when the slot is taken.

    With the ledger off, this is ``await send()``. With it on, the row
    commits before the send. Shielded, so the member timeout cannot cut
    between the send and the end of the row.

    A slot is taken only once a send may have run. A send that reached no
    ``channel.deliver`` (an empty brief, a duplicate, or an error before the
    outbox row) gives its slot back, so a later pass can try again."""
    if not unattended.ledger_enabled():
        return await send()
    return await asyncio.shield(_ledgered_now(org, slot, snap, send))


async def _ledgered_now(org: str, slot: str, snap: Snapshot,
                        send: Callable[[], Awaitable[str]]) -> str:
    run = await unattended.begin(org, BRIEF_JOB, slot,
                                 scheduled_for=snap.day.day_start(snap.now), now=snap.now)
    if not run.fresh:
        return "already"
    mark: list[bool] = []
    token = _attempt.set(mark)
    try:
        got = await send()
    except Exception as exc:
        if not mark:
            await unattended.release(org, run)
        else:
            await unattended.finish(org, run, state="failed", error=exc, now=snap.now)
        raise
    finally:
        _attempt.reset(token)
    if not mark:
        await unattended.release(org, run)
        return got
    state, error = brief_outcome(got)
    await unattended.finish(org, run, state=state, error=error, now=snap.now)
    return got


async def _quiet_day(user: Any, snap: Snapshot, mine: settings.Settings) -> bool:
    """True when quiet hours read this time as a working day. The member's own hours
    may end before the start of the day, and the date of the feed is still yesterday
    then. So with own hours the date on the calendar decides (WN-2)."""
    today = snap.now.astimezone(snap.day.tz).date()
    if mine.quiet is None or today == snap.local_date:
        return snap.working_day
    from gateway.routes.shell import feed

    return await feed._working_day(user, today)


async def _brief_due(org: str, user: Any, snap: Snapshot,
                     mine: settings.Settings) -> tuple[date | None, bool]:
    """The date of the brief that is due now, or None, and True in the hours that
    allow the template. Without an own time, the member's own quiet hours hold the
    brief until they end (WN-2). An own time wins over quiet hours."""
    if not mine.brief:
        return None, False
    if mine.brief_at is None and mine.in_quiet(snap.day, snap.now):
        return None, False
    own = settings.brief_span(mine, snap.day, snap.now, plan.BRIEF_WINDOW_HOURS)
    working = snap.working_day
    if own is not None and own[0] != snap.local_date:
        from gateway.routes.shell import feed

        working = await feed._working_day(user, own[0])
    return (plan.brief_date(snap.day, snap.now, working, own),
            plan.brief_morning(snap.day, snap.now, own))


async def _brief_step(org: str, member: str, snap: Snapshot,
                      reach: tuple[str | None, bool], *, user: Any = None,
                      mine: settings.Settings = settings.DEFAULT,
                      named: list[dict[str, Any]] | None = None,
                      ) -> tuple[str | None, str]:
    """The brief of this pass. Answers what it did, or None, and how the
    brief went: ``free_text`` (its cards need not interrupt), ``template``
    (its cards wait for the full brief) or ``none``. The send of a free-text brief
    logs *named*, the interrupts of this pass."""
    due, morning = await _brief_due(org, user, snap, mine)
    if due is None:
        return None, "none"
    wa_id, is_open = reach
    key, full_key = plan.brief_key(member, due), plan.full_brief_key(member, due)
    # A brief send that a crash cut is marked unknown, and never sent again
    # (AUTO-2). The outbox row of such a send stays planned, so the check
    # below would skip it with no mark.
    if await unattended.recover(org, BRIEF_JOB, key, full_key, now=snap.now):
        return "brief:unknown", "none"
    if not await outbox.brief_planned(org, member, due, key):
        template = flags.brief_template()
        if wa_id is None or is_open:
            # Free text, or the channel skips no_link, as before RE-2a.
            got = await _ledgered(org, key, snap, lambda: send_brief(
                org, member, snap, key=key, reach=reach, record_empty=True,
                mine=mine, on=due, named=named))
            return f"brief:{got}", "free_text" if got == "sent" else "none"
        if template and morning:
            got = await _ledgered(org, key, snap, lambda: send_brief(
                org, member, snap, key=key, template=template, reach=reach,
                mine=mine, on=due))
            # The template named one item. The others wait for the full brief
            # of the first open window, so one pass never sends two paid
            # templates about the same card (review of RE-2a, P2).
            return f"brief:{got}", "template" if got == "sent" else "none"
        return "brief:held", "none"
    if is_open and await outbox.full_brief_due(org, member, due, full_key):
        if await unattended.state_of(org, BRIEF_JOB, key) in ("started", "unknown"):
            # The day's brief possibly reached the member, or its run has no
            # end yet, so the full brief does not follow it as a retry (AUTO-2).
            return None, "none"
        cards = [c for c in plan.on_whatsapp(snap.cards) if mine.whatsapp(c)]
        body = plan.compose_brief(cards, app_url(), due, now=snap.now, hide=mine.hide,
                                  org=flags.link_org(org))
        if body is None:
            return None, "none"
        got = await _ledgered(org, full_key, snap, lambda: _send(
            org, member, kind="brief", cards=plan.brief_items(cards), key=full_key,
            body=body, local_date=due, reach=reach, mine=mine, named=named))
        return f"brief_full:{got}", "free_text" if got == "sent" else "none"
    return None, "none"


async def member_pass(org: str, member: str, now: datetime | None = None) -> str:
    """One member's pass. Answers what it did, for the log and the tests."""
    user = await resolve(org, member)
    if isinstance(user, str):
        return user
    snap = await snapshot(org, user, now)
    if not snap.complete:
        # The next tick reads again. A baseline from a partial read would let
        # every old card interrupt on the tick after it.
        _log.info("reach.read_incomplete", sources=list(snap.unread))
        return "incomplete"

    if not await outbox.has_log(org, member):
        pairs = [plan.pair(c) for c in snap.cards] or [BASELINE_MARK]
        await outbox.log(org, member, pairs, "baseline")
        _log.info("reach.baseline", cards=len(snap.cards))
        return "baseline"

    try:
        reach = await channel.reach_state(org, member)
        # No link: the pass goes on, and the channel skips with no_link.
        yes = reach[0] is None or await consent.consented(org, member, reach[0])
        stopped = None if yes else await consent.stopped_at(org, member, str(reach[0]))
        mine = await settings.of(org, member)
        snap = replace(snap, quiet_day=await _quiet_day(user, snap, mine))
    except Exception as exc:
        _log.warning("reach.state_failed", error_class=type(exc).__name__)
        return "state_failed"

    did: list[str] = []
    logged = await outbox.logged_pairs(org, member)
    candidates = await interrupt_cards(org, member, snap, logged)

    if not yes:
        return await _no_consent_step(org, member, snap, reach, candidates, stopped, mine)

    if await pause.paused(org, member, snap.now):
        # NDG-6 (§19.4): no brief and no interrupt. Nothing is planned or logged,
        # so the first pass after the pause sends them in one message. What the
        # member asked for goes: a request, and the alert before each block.
        did.append("paused")
        asked = [c for c in candidates if mine.whatsapp(c)
                 and c.get(exceptions.RULE_KEY) == exceptions.ASKED_RULE]
        asks = await _request_cards(org, member, snap, did)
        await _message_step(org, member, snap, reach, asked, asks, did, mine)
        return ",".join(did)

    candidates, stay = settings.split(candidates, mine,
                                      seen_rule=flags.settings_allowed(org))
    if stay:
        # Off for the group, or seen in My Day (WN-2). Logged, so a later change of
        # the setting never sends a burst of old items.
        await outbox.log(org, member, map(plan.entry, stay), "skipped")
        did.append(f"stay:{len(stay)}")

    brief, how = await _brief_step(org, member, snap, reach, user=user, mine=mine,
                                   named=candidates)
    if brief is not None:
        did.append(brief)
    if how == "template" and candidates:
        # HELD for the full brief of the first open window.
        did.append("held")
        candidates = []
    if how == "free_text" and candidates:
        # The brief already named them, and its send logged them. One message, not two.
        candidates = []

    # The requests of "Tell me on WhatsApp" (RE-5). A pass that sent a brief
    # sends no request, and so does a pass that sent the message of a LATER, so
    # one pass sends one message at most.
    again = how == "none" and await _again_step(org, member, snap, reach, did, mine)
    if again and candidates:
        # No plan and no log, so a later pass sends them.
        did.append("batch_wait")
        candidates = []
    asks = await _request_cards(org, member, snap, did)
    if asks and (again or how != "none"):
        did.append("requests_wait")
        asks = []
    await _message_step(org, member, snap, reach, candidates, asks, did, mine)
    return ",".join(did) or "nothing"


async def _no_consent_step(org: str, member: str, snap: Snapshot,
                           reach: tuple[str | None, bool],
                           candidates: list[dict[str, Any]],
                           stopped: datetime | None,
                           mine: settings.Settings = settings.DEFAULT) -> str:
    """The rest of a pass for a linked member with no yes to nudges (WN-1).

    No brief, no outbox row and no ledger slot, so a yes of this day can still
    get the brief of this day. The new interrupts and the requests of rules and
    workflows are logged ``skipped``. My Day still shows each card. The
    member's own requests go on alone. One from before *stopped* does not: the
    member asked for it, and then said stop."""
    did = ["no_consent"]
    asks = await _request_cards(org, member, snap, did)
    own, closed = [], list(candidates)
    for a in asks:
        late = stopped is None or datetime.fromisoformat(a["at"]) > stopped
        (own if plan.is_self_request(a) and late else closed).append(a)
    if closed:
        await outbox.log(org, member, map(plan.entry, closed), "skipped")
        _log.info("reach.no_consent", items=len(closed))
    await _message_step(org, member, snap, reach, [], own, did, mine)
    return ",".join(did)


async def interrupt_cards(org: str, member: str, snap: Snapshot,
                          logged: set[plan.Pair]) -> list[dict[str, Any]]:
    """The cards of *snap* that may interrupt, without the pairs of *logged*. The
    WhatsApp pass and the web push (``card_push.py``) both call it.

    A reminder is never one, whatever its class (D114.7, RM-9 lifts it on
    WhatsApp). On web push it has a path of its own."""
    cards = exceptions.with_notify(plan.on_whatsapp(snap.cards),
                                   await block_notify(org, member))
    return plan.interrupt_candidates(cards, logged, snap.now,
                                     rules=brief_flags.exceptions(org),
                                     muted=await muted_rules(org, member),
                                     lowered=snap.lowered)


async def muted_rules(org: str, member: str) -> frozenset[str]:
    """The rules that the member muted. Dark, it reads nothing (BR-5)."""
    if not brief_flags.exceptions(org):
        return frozenset()
    return await outbox.muted_rules(org, member)


async def block_notify(org: str, member: str) -> bool:
    """True when the member asked to be told before each block (BR-5 slice
    2b-2, ``my_day_prefs`` key ``block_notify``). Dark, it reads nothing and
    answers False, so rule 3 matches nothing."""
    if not brief_flags.exceptions(org):
        return False
    return await outbox.block_notify(org, member)


class _Budget:
    """The member's interrupts of today, read once and only when needed."""

    def __init__(self, org: str, member: str, snap: Snapshot) -> None:
        self.org, self.member, self.snap = org, member, snap
        self._sent: int | None = None
        self._urgent: int | None = None
        self._recent: bool | None = None

    async def sent(self) -> int:
        if self._sent is None:
            self._sent = await outbox.interrupts_since(
                self.org, self.member, self.snap.day.day_start(self.snap.now))
        return self._sent

    async def urgent(self) -> int:
        """The urgent messages of today (review of RE-5, P2-1)."""
        if self._urgent is None:
            self._urgent = await outbox.urgent_since(
                self.org, self.member, self.snap.day.day_start(self.snap.now))
        return self._urgent

    async def recent(self) -> bool:
        """True when an interrupt went in the last :data:`BATCH_WINDOW`."""
        if self._recent is None:
            self._recent = await outbox.interrupts_since(
                self.org, self.member, self.snap.now - BATCH_WINDOW) > 0
        return self._recent


def is_urgent_request(card: dict[str, Any]) -> bool:
    """A request of a rule or a workflow at ``urgent``."""
    return (plan.is_request(card) and not plan.is_self_request(card)
            and (card.get("facts") or {}).get("urgency") == "urgent")


async def _ready_requests(asks: list[dict[str, Any]], *, quiet: bool, budget: _Budget,
                          mine: settings.Settings = settings.DEFAULT,
                          ) -> list[dict[str, Any]]:
    """The requests that may go now, by §11.3. The member's own first, then
    at most :data:`MAX_REQUESTS` (§9.2). The rest wait for a later pass.

    A request that the member did not ask for now waits for the batch
    window. In quiet hours an urgent one goes only when no urgent message
    went today, so the night holds one urgent message at most. A member who
    chose a limit of 0 gets no urgent one either (WN-2)."""
    cap = mine.daily_cap(flags.daily_cap())
    urgent_cap = 0 if mine.cap == 0 else cap + 1
    ready = []
    for ask in asks:
        if plan.is_self_request(ask):
            ready.append(ask)  # past the cap, quiet hours and the batch window
            continue
        if await budget.recent():
            continue
        if is_urgent_request(ask):
            # The urgent allowance (§6.1): one send past the cap.
            if await budget.sent() < urgent_cap and not (
                    quiet and await budget.urgent()):
                ready.append(ask)
        elif not quiet and await budget.sent() < cap:
            ready.append(ask)
    ready.sort(key=lambda c: not plan.is_self_request(c))
    ready = ready[:MAX_REQUESTS]
    if quiet and sum(map(is_urgent_request, ready)) > 1:
        # One urgent message holds them all, so a second one waits.
        first = next(c for c in ready if is_urgent_request(c))
        ready = [c for c in ready if c is first or not is_urgent_request(c)]
    return ready


def message_key(member: str, cards: list[dict[str, Any]], now: datetime) -> str:
    """The outbox key of one message of interrupts or requests.

    A message that carries a request adds a bucket of
    :data:`RETRY_BUCKET_SECONDS`, so a failed send may try again in the
    next bucket. A message with an urgent request starts with
    :data:`URGENT_PREFIX`, so the outbox counts it."""
    key = plan.interrupt_key(member, cards)
    if any(plan.is_request(c) for c in cards):
        key = f"{key}:t{int(now.timestamp()) // RETRY_BUCKET_SECONDS}"
    if any(is_urgent_request(c) for c in cards):
        key = f"{URGENT_PREFIX}{key}"
    return key


async def _message_step(org: str, member: str, snap: Snapshot,
                        reach: tuple[str | None, bool], candidates: list[dict[str, Any]],
                        asks: list[dict[str, Any]], did: list[str],
                        mine: settings.Settings = settings.DEFAULT) -> None:
    """The one message of the pass after the brief: the interrupts and the
    requests, under the window, quiet hours and the cap."""
    wa_id, is_open = reach
    closed = wa_id is not None and not is_open
    working = snap.working_day if snap.quiet_day is None else snap.quiet_day
    quiet = settings.quiet_now(mine, snap.day, snap.now, working)
    budget = _Budget(org, member, snap)

    go: list[dict[str, Any]] = []
    needs_you: str | None = None
    if candidates:
        needs_you = flags.needs_you_template() if closed else None
        if closed and needs_you is None:
            # HELD: no plan and no log. The first pass with the window open
            # sends them, and the cap and the quiet hours apply then.
            did.append("held")
        elif quiet:
            await outbox.log(org, member, map(plan.entry, candidates), "quiet")
            did.append("quiet")
        elif await budget.sent() >= mine.daily_cap(flags.daily_cap()):
            await outbox.log(org, member, map(plan.entry, candidates), "capped")
            did.append("capped")
        elif await budget.recent():
            # The batch window (D-RE-4): no plan and no log, so the first
            # pass after the window sends them in one message.
            did.append("batch_wait")
        else:
            go = candidates

    if asks and not closed and await channel.number_waits(org, member):
        # HELD: the number of the company cannot send now (WN-10). Nothing is
        # logged, so the first pass with the number back sends it.
        did.append("requests_held")
        asks = []

    if asks and closed:
        # HELD: no template fits a request. Nothing is logged, so the first
        # pass with the window open sends it, inside its own rules.
        did.append("requests_held")
        asks = []

    if go and needs_you is not None:
        name = await first_name(org, member)
        sends = Template(needs_you, plan.needs_you_params(name, go, snap.now,
                                                          hide=mine.hide))
        key = plan.interrupt_key(member, go)
        # The template names the first card and counts the others. LATER moves what
        # the member saw. With the details hidden, that is the count of them all.
        sent = await _send(org, member, kind="interrupt", cards=go, key=f"{key}:tpl",
                           shown=None if mine.hide else go[:1],
                           body=plan.compose_interrupt(go, app_url(), now=snap.now,
                                                       hide=mine.hide, org=flags.link_org(org)),
                           local_date=snap.local_date, template=sends, reach=reach,
                           mine=mine)
        did.append(f"interrupt:{sent}")
        return

    ready = (await _ready_requests(asks, quiet=quiet, budget=budget, mine=mine)
             if asks else [])
    if len(ready) < len(asks):
        did.append("requests_wait")
    # The member's own requests first, then the feed, then rule and workflow
    # requests, so a long request body never pushes a feed line out of the
    # message (review of RE-5 fix round 1, P2).
    own = [c for c in ready if (c.get("facts") or {}).get("self")]
    rest = [c for c in ready if not (c.get("facts") or {}).get("self")]
    body, cards = plan.compose_message(own + go + rest, app_url(), now=snap.now,
                                       hide=mine.hide, org=flags.link_org(org)) \
        if ready or go else ("", [])
    if not cards:
        return
    if len(cards) < len(ready) + len(go):
        # The lines that did not fit stay open for a later pass (P1-5).
        did.append("overflow_wait")
    body = plan.with_hint(body, cards, flags.link_org(org))
    own_act = all(plan.is_self_request(c) for c in cards)
    kind = "request" if own_act else "interrupt"
    sent = await _send(org, member, kind=kind, cards=cards,
                       key=message_key(member, cards, snap.now), body=body,
                       local_date=snap.local_date, reach=reach,
                       record=body if mine.hide else plan.thread_record(cards, body),
                       own_act=own_act, mine=mine)
    did.append(f"{kind}:{sent}")


async def _again_step(org: str, member: str, snap: Snapshot,
                      reach: tuple[str | None, bool], did: list[str],
                      mine: settings.Settings) -> bool:
    """The one more message of a LATER (WN-4 part B, §20.9). True when it tried a send.

    It holds the cards of the first message that are open again, and no other. It
    counts in the limit of the day. It waits for the batch window, for the 24-hour
    window and for the number of the company. Quiet hours, a full limit, the end of
    the day and no open card each end it. The key of its row holds the id of the
    first message, so no second one can go, also after a failed send."""
    due = await outbox.due_again(org, member, snap.now)
    if not due:
        return False
    working = snap.working_day if snap.quiet_day is None else snap.quiet_day
    budget = _Budget(org, member, snap)
    ended = (settings.quiet_now(mine, snap.day, snap.now, working)
             or await budget.sent() >= mine.daily_cap(flags.daily_cap()))
    for nudge in due:
        ids = {c.get("id") for c in nudge.cards}
        cards = [c for c in plan.on_whatsapp(snap.cards)
                 if c["signal_id"] in ids and plan.is_open(c)]
        cards = settings.split(cards, mine, seen_rule=flags.settings_allowed(org))[0]
        if ended or not cards or nudge.sent_at < snap.day.day_start(snap.now):
            await outbox.remind(org, member, nudge.id, None)
            did.append("again_ended")
            continue
        if (reach[0] is None or not reach[1] or await budget.recent()
                or await channel.number_waits(org, member)):
            did.append("again_wait")
            return False
        body, kept = plan.compose_message(cards, app_url(), now=snap.now, hide=mine.hide,
                                          org=flags.link_org(org))
        body = plan.with_hint(body, kept, flags.link_org(org))
        sent = await _send(org, member, kind="interrupt", cards=kept,
                           key=f"{outbox.AGAIN_PREFIX}{nudge.id}", body=body,
                           local_date=snap.local_date, reach=reach,
                           record=body if mine.hide else plan.thread_record(kept, body),
                           mine=mine)
        did.append(f"again:{sent}")
        return True  # the batch window holds the next one
    return False


async def _request_cards(org: str, member: str, snap: Snapshot,
                         did: list[str]) -> list[dict[str, Any]]:
    """The cards of the member's open requests. Logs the expired ones
    ``expired``. A failed read only waits for the next pass."""
    try:
        rows = await requests.undelivered(org, member)
    except Exception as exc:
        _log.warning("reach.requests_failed", error_class=type(exc).__name__)
        return []
    live, gone = requests.split(rows, snap.now)
    if gone:
        await outbox.log(org, member,
                         (plan.pair(requests.card(r, member)) for r in gone), "expired")
        did.append(f"expired:{len(gone)}")
    return [requests.card(r, member) for r in live]


# ── The loop ────────────────────────────────────────────────────────────────


async def _one(org: str, member: str, now: datetime | None) -> str:
    # Its own task, because member_context binds a tenant and never releases it.
    task = asyncio.get_running_loop().create_task(member_pass(org, member, now),
                                                  name="reach-member")
    try:
        return await asyncio.wait_for(task, MEMBER_TIMEOUT_S)
    except TimeoutError:
        _log.warning("reach.member_timed_out")
        await _note_failure(org, "MemberTimeout")
        return "timeout"
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # one member must not stop the others
        _log.warning("reach.member_failed", error_class=type(exc).__name__)
        await _note_failure(org, exc)
        return "failed"


async def _note_failure(org: str, error: object) -> None:
    """Count one failed member pass in its incident (AUTO-2). Never raises."""
    try:
        await unattended.record_failure(org, MEMBER_JOB, error)
    except Exception as exc:
        _log.warning("reach.incident_failed", error_class=type(exc).__name__)


async def _home(member: str) -> str | None:
    """The one org of *member*, or None. A member with two active orgs has no
    answer here, and a failed read gives None, so the next tick asks again."""
    from acb_auth import access

    try:
        _, org = await asyncio.wait_for(access.resolve_identity(member), MEMBER_TIMEOUT_S)
    except Exception as exc:  # one member must not stop the others
        _log.warning("reach.home_unreadable", error_class=type(exc).__name__)
        return None
    return str(org).lower() if org else None


async def run_tick(now: datetime | None = None) -> dict[tuple[str, str], str]:
    """One pass over each allowed org and member, one member at a time. With
    ``*``, a member has a pass in their own org too (WN-1)."""
    if not flags.enabled():
        return {}
    done: dict[tuple[str, str], str] = {}
    each = flags.each_org()
    for member in sorted(flags.members()):
        orgs = set(flags.orgs())
        if each and (home := await _home(member)) is not None:
            orgs.add(home)
        for org in sorted(orgs):
            if _stopping.is_set():
                return done
            done[(org, member)] = await _one(org, member, now)
    return done


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("reach.loop_error", error_class=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=TICK_SECONDS)


async def start_reach_loop() -> bool:
    """Start the loop when ``REACH_ENABLED`` is on. Idempotent."""
    global _task
    if not flags.enabled():
        _log.info("reach.loop.disabled")
        return False
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="reach-loop")
    _log.info("reach.loop.started", tick_secs=TICK_SECONDS)
    return True


async def stop_reach_loop() -> None:
    """Stop the loop and wait for a tick in progress. Safe when it never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("reach.loop.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still
