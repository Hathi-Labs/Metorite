"""The one writer of ``reach_outbox`` and ``reach_signal_log`` (WS-59 RE-1a).

Spec: ``project-docs/specs/proactive_reach.md`` §6 and §7. Migration
``266_reach_outbox.sql``. Migration ``350_reach_signal_log_rating.sql`` adds
the rule and the rating of one alert (``core_brief.md`` §6, BR-5 slice
2b-1): :func:`log` writes ``rule_id`` and :func:`rate_alert` writes
``feedback``. ``tests/unit/test_reach_exceptions_feedback_r8.py`` runs that
SQL on a real Postgres.

Each function opens ``tenant_session(org)`` with the org the caller resolved,
so RLS binds every statement (R5). The organization column takes its value
from the bound tenant, never from a parameter. ``tests/unit/test_reach_r8.py``
runs this SQL on a real Postgres.

**The web push rows** (WS-66 RE-9b, ``calendar_events_reminders.md`` §5.6).
The channel ``web_push`` holds one push of one reminder step. Two helpers
take the CALLER's session, because the reminder loop plans the row in the
transaction of the step: :func:`plan_push` and :func:`pushes_counted`. The
send step runs after that commit, so its helpers open their own
``tenant_session(org)`` here, and nowhere else: :func:`planned_pushes`,
:func:`claim_push`, :func:`release_push` and :func:`finish_push`.

A send step CLAIMS a planned row before it sends: ``reason = 'sending'`` and
``sent_at`` = the claim time, for :data:`PUSH_LEASE_S` seconds. A second
worker skips a row under a live claim. A crash leaves the row planned, and a
later tick claims it again once the claim is old, so delivery is at least
once. The WhatsApp reads count ``channel = 'whatsapp'`` only, so a push row
never counts in the WhatsApp cap. ``tests/unit/test_reach_push.py`` runs this
SQL on a real Postgres.

**The sent rows** (WS-BRIEF BR-7b-1, ``core_brief.md`` §8). The close-out
lists each row that went to the member today as an act. :func:`sent_rows` is
that read, on every channel. It opens its own ``tenant_session(org)`` and
filters on the member. ``tests/unit/test_audit_acts_read_r8.py`` runs it on
a real Postgres.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from acb_common.db import tenant_session
from sqlalchemy import text

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The source of each row that Reach adds: one row when the org still has the member
#: ``:m``, and none after a purge (task 7531). The lock holds until the commit, so a
#: purge waits for this write and then deletes it. A purge that runs now holds the
#: member already. Then ``SKIP LOCKED`` adds nothing, and no nudge waits for a purge.
#: Only a purge and a sign-in hold that row. ``members.purge_member_rows`` is the
#: other half.
STILL_HERE = (
    "FROM (SELECT 1 FROM app_user "
    f"WHERE organization_id = {_BOUND_ORG} AND lower(email) = lower(CAST(:m AS text)) "
    "LIMIT 1 FOR KEY SHARE SKIP LOCKED) still_here"
)

_LOGGED_SQL = (
    "SELECT signal_id, fingerprint FROM reach_signal_log "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m"
)

_ANY_LOG_SQL = (
    "SELECT EXISTS (SELECT 1 FROM reach_signal_log "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m)"
)

#: The item of a link in a message (WN-4): the signal id whose digest is the
#: key of ``item_link.item_key``, among the messages that Reach planned for this
#: member in the last 30 days. The state is not tested, because a send that
#: timed out may have arrived.
_SIGNAL_OF_KEY_SQL = (
    "SELECT s.id FROM reach_outbox o CROSS JOIN LATERAL unnest(o.signal_ids) AS s(id) "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.member_email = :m "
    "AND o.created_at >= now() - interval '30 days' "
    "AND left(encode(sha256(convert_to(s.id, 'UTF8')), 'hex'), 32) = :key LIMIT 1"
)

#: The first open of a link marks the newest message that holds the link (WN-9).
#: A brief names more items than it shows, and a template message has no link.
_MARK_OPENED_SQL = (
    f"UPDATE reach_outbox SET opened_at = now() WHERE organization_id = {_BOUND_ORG} "
    "AND opened_at IS NULL AND id = ("
    f"SELECT o.id FROM reach_outbox o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.member_email = :m AND o.channel = 'whatsapp' AND o.state = 'sent' "
    "AND o.created_at >= now() - interval '30 days' "
    "AND o.regime IS DISTINCT FROM 'template' "
    "AND position('item=' || :key IN o.body) > 0 "
    "ORDER BY o.created_at DESC LIMIT 1)"
)

#: The key of the one more message of a LATER starts so. The id of the first
#: message follows, and the unique key of the table then allows one only.
AGAIN_PREFIX = "again:"

#: The nudge that a WhatsApp reply quotes (WN-4 part B). A send with no clear
#: answer may have arrived, so it counts too.
_NUDGE_SQL = (
    "SELECT id::text AS id, kind, cards, COALESCE(sent_at, created_at) AS sent_at, "
    f"dedupe_key LIKE '{AGAIN_PREFIX}%' AS again FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND channel = 'whatsapp' AND provider_message_id = :pm "
    "AND (state = 'sent' OR reason = 'send_unsure') "
    "AND created_at >= now() - interval '30 days' ORDER BY created_at DESC LIMIT 1"
)

_FEWER_SQL = (
    "UPDATE reach_outbox SET feedback = 'not_here', "
    "feedback_at = COALESCE(feedback_at, now()) "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND id = CAST(:id AS uuid)"
)

#: No row of the one more message exists for the row ``o``.
_NOT_AGAIN = (
    "NOT EXISTS (SELECT 1 FROM reach_outbox a WHERE a.organization_id = o.organization_id "
    f"AND a.dedupe_key = '{AGAIN_PREFIX}' || o.id::text)"
)

_REMIND_SQL = (
    "UPDATE reach_outbox o SET remind_at = CAST(:at AS timestamptz) "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.member_email = :m "
    f"AND o.id = CAST(:id AS uuid) AND {_NOT_AGAIN} RETURNING o.id"
)

#: A LATER lives for one day, so three days cover each zone.
_AGAIN_DUE_SQL = (
    "SELECT o.id::text AS id, o.kind, o.cards, o.remind_at AS sent_at, false AS again "
    f"FROM reach_outbox o WHERE o.organization_id = {_BOUND_ORG} AND o.member_email = :m "
    "AND o.channel = 'whatsapp' AND o.created_at >= now() - interval '3 days' "
    f"AND o.remind_at <= CAST(:now AS timestamptz) AND {_NOT_AGAIN} "
    "ORDER BY o.remind_at, o.id"
)

_LOG_SQL = (
    "INSERT INTO reach_signal_log (organization_id, member_email, signal_id, "
    f"fingerprint, outcome, outbox_id, rule_id) SELECT {_BOUND_ORG}, CAST(:m AS text), "
    f":s, :f, :o, CAST(:ob AS uuid), :r {STILL_HERE} "
    "ON CONFLICT (organization_id, member_email, signal_id, fingerprint) DO NOTHING"
)

#: The rating of one alert (BR-5 slice 2b-1, migration 350). It changes the
#: NEWEST log row of the member's card and rule that Reach SENT, in the bound
#: tenant, and no other row. A row with another outcome (``capped``,
#: ``quiet``, ``deferred``, ``skipped``) sent no message, so the member never
#: saw it and cannot rate it. The member predicate compares the address with
#: no case, as each other read of the member does, and keeps member B's row
#: out. The tenant predicate sits beside RLS. A second rating overwrites the
#: first.
_RATE_SQL = (
    "UPDATE reach_signal_log SET feedback = :fb, feedback_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND lower(member_email) = lower(:m) "
    "AND signal_id = :s AND rule_id = :r AND outcome = 'sent' "
    "AND fingerprint = (SELECT fingerprint FROM reach_signal_log "
    f"WHERE organization_id = {_BOUND_ORG} AND lower(member_email) = lower(:m) "
    "AND signal_id = :s AND rule_id = :r AND outcome = 'sent' "
    "ORDER BY created_at DESC, fingerprint DESC LIMIT 1)"
)

_PLAN_SQL = (
    "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
    "signal_ids, dedupe_key, body, state, local_date, cards) SELECT "
    f"{_BOUND_ORG}, CAST(:m AS text), 'whatsapp', :k, CAST(:ids AS text[]), :key, :body, "
    f"'planned', CAST(:d AS date), CAST(:cards AS jsonb) {STILL_HERE} "
    "ON CONFLICT (organization_id, dedupe_key) DO NOTHING RETURNING id::text"
)

_FINISH_SQL = (
    "UPDATE reach_outbox SET state = :st, regime = :rg, reason = :r, "
    "provider_message_id = :pm, "
    "sent_at = CASE WHEN :st = 'sent' THEN now() ELSE sent_at END "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    "AND state = 'planned'"
)

#: The WhatsApp interrupts that went since a time: the budget of the Reach
#: loop. A web push row never counts here (WS-66 RE-9b).
_SENT_SINCE_SQL = (
    "SELECT count(*) FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND channel = 'whatsapp' "
    "AND kind = 'interrupt' AND state = 'sent' AND created_at >= :since"
)

#: The urgent messages that went since a time (review of RE-5, P2-1). The
#: loop gives such a message a key that starts ``urgent:``. WhatsApp only.
_URGENT_SINCE_SQL = (
    "SELECT count(*) FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND channel = 'whatsapp' "
    "AND kind = 'interrupt' AND state = 'sent' AND created_at >= :since "
    "AND dedupe_key LIKE 'urgent:%'"
)

# ── The web push rows (WS-66 RE-9b) ─────────────────────────────────────────

#: Seconds that a claim of a send step holds a planned push row. It covers the
#: send budget of one member's devices (``push.sender.SEND_BUDGET_S``, 20) with
#: room to spare, and it is short enough that a crash costs one or two ticks.
PUSH_LEASE_S = 120

#: True while another send step holds the row.
_HELD = (
    "(reason IS NOT DISTINCT FROM 'sending' "
    "AND sent_at > now() - make_interval(secs => :lease))"
)

_PLAN_PUSH_SQL = (
    "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
    "signal_ids, dedupe_key, body, state, local_date, not_before) SELECT "
    f"{_BOUND_ORG}, CAST(:m AS text), 'web_push', :k, CAST(:ids AS text[]), :key, :body, "
    f"'planned', CAST(:d AS date), CAST(:nb AS timestamptz) {STILL_HERE} "
    "ON CONFLICT (organization_id, dedupe_key) DO NOTHING RETURNING id::text"
)

#: The pushes of one kind that count against its cap for one member and one
#: local date: each one sent, and each one that another send step holds now.
#: ``:self`` is the row that the caller holds, so it never counts itself.
#: The pushes of email rules (key ``mail:``) count apart from the rest of
#: their kind, so an agent question never uses up their day (task 6997).
_PUSHES_COUNTED_SQL = (
    "SELECT count(*) FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND channel = 'web_push' AND kind = :k AND local_date = :d "
    "AND (dedupe_key LIKE 'mail:%') = CAST(:mail AS boolean) "
    "AND id <> CAST(:self AS uuid) "
    f"AND (state = 'sent' OR (state = 'planned' AND {_HELD}))"
)

#: The mail pushes of one member and one local date that went out or still
#: wait. ``:key`` is the push that the caller plans, so a second run of one
#: rule on one mail never counts itself.
_MAIL_TAKEN_SQL = (
    "SELECT count(*) FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND channel = 'web_push' AND local_date = :d AND dedupe_key LIKE 'mail:%' "
    "AND dedupe_key <> :key AND state IN ('planned', 'sent')"
)

# ── The rows of an interrupt card (NDG-5, ``reach/card_push.py``) ───────────

_KNOWN_KEYS_SQL = (
    "SELECT dedupe_key FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND dedupe_key = ANY(CAST(:keys AS text[]))"
)

#: A card that sends nothing, so that no later pass plans it.
_NOTE_PUSH_SQL = (
    "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
    "signal_ids, dedupe_key, body, state, reason, local_date) SELECT "
    f"{_BOUND_ORG}, CAST(:m AS text), 'web_push', :k, CAST(:ids AS text[]), :key, :body, "
    f"'skipped', :r, CAST(:d AS date) {STILL_HERE} "
    "ON CONFLICT (organization_id, dedupe_key) DO NOTHING"
)

#: The row of the first pass of a member. ``local_date`` is the day of the last
#: pass, and ``created_at`` is the time from which a card counts as new.
_START_SQL = (
    "SELECT created_at, local_date FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND dedupe_key = :key"
)
_TOUCH_START_SQL = (
    "UPDATE reach_outbox SET local_date = :d, "
    "created_at = CASE WHEN CAST(:fresh AS boolean) THEN now() ELSE created_at END "
    f"WHERE organization_id = {_BOUND_ORG} AND dedupe_key = :key"
)

#: The items that an email rule already pushed to the member ("Notify me").
_MAILED_SQL = (
    "SELECT DISTINCT s.id FROM reach_outbox o CROSS JOIN LATERAL unnest(o.signal_ids) AS s(id) "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.member_email = :m "
    "AND o.channel = 'web_push' AND o.dedupe_key LIKE 'mail:%' "
    "AND o.state IN ('planned', 'sent') AND s.id = ANY(CAST(:ids AS text[]))"
)

#: A card row that no pass read for a day: the member left, or has no device now.
_EXPIRE_CARDS_SQL = (
    "UPDATE reach_outbox SET state = 'skipped', reason = 'expired', sent_at = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND channel = 'web_push' AND state = 'planned' "
    "AND dedupe_key LIKE 'card:%' AND reason IS DISTINCT FROM 'paused' "
    f"AND NOT {_HELD} AND created_at < now() - interval '1 day'"
)

#: When the last interrupt push of the member went, plus the window, while that
#: time is still to come. A push that another step sends now counts, and its
#: ``sent_at`` is the claim. The push of an email rule is the member's own ask, so
#: it opens no window. On the clock of the database, as ``not_before`` is.
_WINDOW_ENDS_SQL = (
    "SELECT max(sent_at) + make_interval(secs => :w) FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND channel = 'web_push' AND kind = 'interrupt' AND id <> CAST(:self AS uuid) "
    f"AND (state = 'sent' OR (state = 'planned' AND {_HELD})) "
    "AND dedupe_key NOT LIKE 'mail:%' "
    "AND sent_at > now() - make_interval(secs => :w)"
)

_WAIT_SQL = (
    "UPDATE reach_outbox SET reason = 'window', sent_at = NULL, not_before = :until "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    "AND channel = 'web_push' AND state = 'planned'"
)

_JOIN_SQL = (
    "UPDATE reach_outbox SET signal_ids = CAST(:ids AS text[]) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    "AND channel = 'web_push' AND state = 'planned'"
)

_CLOSE_JOINED_SQL = (
    "UPDATE reach_outbox SET state = 'skipped', reason = 'batched', sent_at = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND channel = 'web_push' "
    "AND state = 'planned' AND dedupe_key LIKE 'card:%' "
    "AND id = ANY(CAST(:ids AS uuid[]))"
)

#: A row before its ``not_before`` waits, so it takes no place in a batch.
_DUE = "(not_before IS NULL OR not_before <= now())"

#: The reason of a planned row that a pause holds (NDG-6, ``reach/pause.py``).
#: Its ``not_before`` is the end of the pause. No send step ever claims one:
#: the batch closes it.
PAUSED = "paused"
#: The outcome of a claim that gives its row back for a later pass (NDG-5).
WAITS = "waits"

#: The planned push rows that no send step holds, one member after another,
#: the oldest first. A row that a pause held gives the kind :data:`PAUSED`.
#: Each tick reads it for each org, so the partial index
#: ``reach_outbox_push_planned_idx`` of migration 318 serves it.
#: The held rows come after the reminders, because their batch can read a summary
#: (NDG-6). The two summary kinds go last, and the counts of the groups after each due
#: summary (TC-9d), because their read is the heavier one. A morning of
#: summaries is a long queue, and a reminder that fires at an exact time must
#: never wait behind it (RX-5).
#: The rows of an interrupt card (NDG-5) are not here, because ``card_push`` sends
#: them in a loop of its own. One that a pause held is here, for the batch.
_PLANNED_PUSHES_SQL = (
    "SELECT id::text, CASE WHEN reason = 'paused' THEN 'paused' ELSE kind END AS kind "
    "FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND channel = 'web_push' "
    f"AND state = 'planned' AND NOT {_HELD} AND {_DUE} "
    "AND (dedupe_key NOT LIKE 'card:%' OR reason IS NOT DISTINCT FROM 'paused') "
    "ORDER BY CASE WHEN reason = 'paused' THEN 1 WHEN reach_outbox.kind = 'due_summary' THEN 2 "
    "WHEN reach_outbox.kind = 'groups_summary' THEN 3 ELSE 0 END, "
    "member_email, created_at, id LIMIT :n"
)

#: The card rows of one member that a send step may take now, the oldest first.
_DUE_CARDS_SQL = (
    "SELECT id::text, dedupe_key FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND channel = 'web_push' "
    f"AND state = 'planned' AND NOT {_HELD} AND {_DUE} "
    "AND reason IS DISTINCT FROM 'paused' AND dedupe_key LIKE 'card:%' "
    "AND member_email = :m ORDER BY created_at, id"
)

#: The claim. One statement, so two workers never both hold the row. The age
#: is read on the database clock, the clock of ``created_at``.
_CLAIM_PUSH_SQL = (
    "UPDATE reach_outbox SET reason = 'sending', sent_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    f"AND channel = 'web_push' AND state = 'planned' AND NOT {_HELD} AND {_DUE} "
    "AND reason IS DISTINCT FROM 'paused' "
    "RETURNING id::text, member_email, kind, dedupe_key, local_date, "
    "EXTRACT(EPOCH FROM now() - COALESCE(not_before, created_at)) AS age_s, "
    "signal_ids, EXTRACT(EPOCH FROM now() - created_at) AS total_s"
)

#: One member's claims wait for each other until the commit, so the count of
#: the cap sees the claim of a second worker (``pushes_counted``).
_MEMBER_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended("
    "'reach_push:' || current_setting('app.tenant_id', true) || ':' || lower(:m), 0))"
)

# ── The rows that a pause holds (NDG-6) ─────────────────────────────────────

_HOLD_SQL = (
    "UPDATE reach_outbox SET reason = 'paused', sent_at = NULL, not_before = :until "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    "AND channel = 'web_push' AND state = 'planned'"
)

_HELD_ROWS = (
    f"WHERE organization_id = {_BOUND_ORG} AND channel = 'web_push' "
    "AND state = 'planned' AND reason = 'paused' "
)

_MOVE_HELD_SQL = (
    f"UPDATE reach_outbox SET not_before = COALESCE(CAST(:until AS timestamptz), now()) {_HELD_ROWS}"
    "AND lower(member_email) = lower(:m)"
)

_HELD_MEMBER_SQL = (
    f"SELECT member_email FROM reach_outbox {_HELD_ROWS}AND id = CAST(:id AS uuid)"
)

#: The member of the held row :id, when a pause holds a card row of theirs.
_HELD_CARD_MEMBER_SQL = (
    "SELECT o.member_email FROM reach_outbox o "
    f"WHERE o.organization_id = {_BOUND_ORG} AND o.id = CAST(:id AS uuid) "
    f"AND EXISTS (SELECT 1 FROM reach_outbox c WHERE c.organization_id = {_BOUND_ORG} "
    "AND c.channel = 'web_push' AND c.state = 'planned' AND c.reason = 'paused' "
    "AND c.dedupe_key LIKE 'card:%' AND lower(c.member_email) = lower(o.member_email))"
)

_HELD_LIST_SQL = (
    "SELECT id::text, member_email, kind, dedupe_key, local_date, signal_ids, "
    "EXTRACT(EPOCH FROM now() - COALESCE(not_before, created_at)) AS age_s "
    f"FROM reach_outbox {_HELD_ROWS}"
    "AND lower(member_email) = lower(:m) ORDER BY created_at, id"
)

_CLOSE_HELD_SQL = (
    f"UPDATE reach_outbox SET state = 'skipped', reason = 'batched' {_HELD_ROWS}"
    "AND id = ANY(CAST(:ids AS uuid[]))"
)

_RELEASE_PUSH_SQL = (
    "UPDATE reach_outbox SET reason = :r, sent_at = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    "AND channel = 'web_push' AND state = 'planned'"
)

_FINISH_PUSH_SQL = (
    "UPDATE reach_outbox SET state = :st, reason = :r, "
    "sent_at = CASE WHEN :st = 'sent' THEN now() ELSE NULL END "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:id AS uuid) "
    "AND channel = 'web_push' AND state = 'planned'"
)

#: The key kind of a brief that the member asks for by hand (``POST /reach/brief``).
BY_HAND = "brief-now"

#: The briefs of the date. A brief by hand before the start of the morning holds the day
#: before (``settings.brief_row_day``). When the member then moves the morning to an
#: earlier time, that brief went after the start, so it is the one of the date.
_OF_DAY = (
    "(local_date = CAST(:d AS date) OR (local_date = CAST(:d AS date) - 1 "
    f"AND dedupe_key LIKE '{BY_HAND}:%' AND created_at >= CAST(:since AS timestamptz)))"
)

_BRIEF_SQL = (
    "SELECT EXISTS (SELECT 1 FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    f"AND kind = 'brief' AND {_OF_DAY} "
    "AND (dedupe_key = :key OR state = 'sent'))"
)

#: A template brief went out for the date, and its full brief did not yet
#: (RE-2a). The full brief has its own key, so the second EXISTS reads it. A free
#: text brief with no clear answer may have arrived, so it calls for none (WN-10b).
_FULL_DUE_SQL = (
    "SELECT EXISTS (SELECT 1 FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    f"AND kind = 'brief' AND {_OF_DAY} "
    "AND ((state = 'sent' AND regime = 'template') OR (state = 'failed' "
    "AND NOT (COALESCE(reason, '') = 'send_unsure' AND COALESCE(regime, '') = 'free_text')))) "
    "AND NOT EXISTS (SELECT 1 FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND dedupe_key = :key)"
)

#: The rows that went to one member in a window, on every channel (BR-7b-1,
#: ``core_brief.md`` §8). A read: the close-out lists them as acts.
_SENT_ROWS_SQL = (
    "SELECT id::text, channel, kind, signal_ids, sent_at FROM reach_outbox "
    f"WHERE organization_id = {_BOUND_ORG} AND member_email = :m "
    "AND state = 'sent' AND sent_at >= :since AND sent_at < :until "
    "AND dedupe_key NOT LIKE 'mail:%' "
    "ORDER BY sent_at, id LIMIT :n"
)
#: The most rows that :func:`sent_rows` gives.
SENT_ROWS_MAX = 50


async def logged_pairs(org: str, member: str) -> set[tuple[str, str]]:
    """Every ``(signal_id, fingerprint)`` Reach logged for *member*."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_LOGGED_SQL), {"m": member})).all()
    return {(str(r[0]), str(r[1])) for r in rows}


async def signal_of_key(org: str, member: str, key: str) -> str | None:
    """The signal id behind the *key* of a message link, or None when Reach
    planned no such message for this member (WN-4, ``item_link.py``)."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_SIGNAL_OF_KEY_SQL),
                                {"m": member.strip().lower(), "key": key})).first()
    return None if row is None else str(row[0])


async def mark_opened(org: str, member: str, key: str) -> None:
    """Note that *member* opened a link of a message (WN-9). It never raises:
    a count must not stop the open."""
    from acb_common import get_logger

    try:
        async with tenant_session(org) as db:
            await db.execute(text(_MARK_OPENED_SQL),
                             {"m": member.strip().lower(), "key": key})
    except Exception as exc:
        get_logger("gateway.reach.outbox").warning(
            "reach.mark_opened_failed", error=type(exc).__name__)


async def muted_rules(org: str, member: str) -> frozenset[str]:
    """The exception rules that *member* muted in ``my_day_prefs`` (BR-5).
    The session opens here, the one site of Reach. A read error is logged and
    counts as no mutes, so a fault never silences the loop."""
    from acb_common import get_logger

    from gateway.routes.shell.prefs import muted_rules as read

    try:
        async with tenant_session(org) as db:
            return await read(db, member)
    except Exception as exc:
        get_logger(__name__).warning("reach.mutes_failed", error_class=type(exc).__name__)
        return frozenset()


async def block_notify(org: str, member: str) -> bool:
    """True when *member* turned on ``block_notify`` in ``my_day_prefs``
    (BR-5 slice 2b-2, Q8). The session opens here, as for :func:`muted_rules`.
    A read error is logged and counts as off. Off is the state before the
    setting, so a fault never sends an alert that the member did not ask
    for."""
    from acb_common import get_logger

    from gateway.routes.shell.prefs import block_notify as read

    try:
        async with tenant_session(org) as db:
            return await read(db, member)
    except Exception as exc:
        get_logger(__name__).warning("reach.block_notify_failed",
                                     error_class=type(exc).__name__)
        return False


async def has_log(org: str, member: str) -> bool:
    """True when Reach logged any card for *member*. False is the first run."""
    async with tenant_session(org) as db:
        return bool((await db.execute(text(_ANY_LOG_SQL), {"m": member})).scalar())


async def log(org: str, member: str,
              pairs: Iterable[tuple[str, str] | tuple[str, str, str | None]], outcome: str,
              outbox_id: str | None = None) -> int:
    """Log *pairs* with *outcome*. A pair already logged keeps its row.

    An item is a ``(signal_id, fingerprint)`` pair, or ``plan.entry`` of a
    card: the pair and the id of the rule that let it in (BR-5 slice 2b-1).
    The id goes to ``rule_id``, so one card under one rule is one row.

    Any other shape raises ValueError before any SQL runs: a string, a
    tuple of one item or of four, or a part that is not a string. The rule
    id may be None."""
    params = []
    for item in pairs:
        if not isinstance(item, tuple) or len(item) not in (2, 3):
            raise ValueError("a log item is a (signal_id, fingerprint[, rule_id]) tuple")
        signal_id, fingerprint = item[0], item[1]
        rule_id = item[2] if len(item) == 3 else None
        if not isinstance(signal_id, str) or not isinstance(fingerprint, str):
            raise ValueError("a log item needs a str signal_id and fingerprint")
        if rule_id is not None and not isinstance(rule_id, str):
            raise ValueError("the rule_id of a log item is a str or None")
        params.append({"m": member, "s": signal_id, "f": fingerprint, "o": outcome,
                       "ob": outbox_id, "r": rule_id})
    if not params:
        return 0
    async with tenant_session(org) as db:
        for p in params:
            await db.execute(text(_LOG_SQL), p)
    return len(params)


async def rate_alert(org: str, member: str, signal_id: str, rule_id: str,
                     feedback: str) -> bool:
    """Store *member*'s rating of one alert: the card *signal_id* under the
    rule *rule_id* (BR-5 slice 2b-1, ``core_brief.md`` §6).

    The caller resolves *org* and *member* from the session, never from the
    request (R5). *feedback* is one of ``exceptions.FEEDBACK``, and *rule_id*
    is a row of ``exceptions.RULES``. Anything else raises ValueError before
    any SQL runs. The rating lands on the newest log row of that card and
    rule whose outcome is ``sent``, under any spelling of *member*. A second
    rating replaces the first. Answers True when a row took it, and False
    when Reach sent no such alert to the member.

    A rating only stores. It mutes no rule and changes no budget."""
    from gateway.reach import exceptions

    if feedback not in exceptions.FEEDBACK:
        raise ValueError(f"feedback must be one of {exceptions.FEEDBACK}")
    if rule_id not in {r.id for r in exceptions.RULES}:
        raise ValueError("unknown rule")
    if not signal_id or not member:
        raise ValueError("a rating needs a card and a member")
    async with tenant_session(org) as db:
        result: Any = await db.execute(text(_RATE_SQL), {
            "fb": feedback, "m": member, "s": signal_id, "r": rule_id})
    return bool(getattr(result, "rowcount", 0))


async def plan(org: str, member: str, *, kind: str, signal_ids: list[str],
               key: str, body: str, local_date: date | None,
               cards: list[dict[str, str]] | None = None) -> str | None:
    """Insert one planned message. Answers its id, or None when the key
    already exists, so a plan sends once. None also after a purge of the member. *cards* is what LATER moves
    (``plan.stored_cards``)."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_PLAN_SQL), {
            "m": member, "k": kind, "ids": signal_ids, "key": key, "body": body,
            "d": local_date, "cards": json.dumps(cards) if cards else None})).first()
    return None if row is None else str(row[0])


@dataclass(frozen=True)
class Nudge:
    """One message that a reply quotes, or that is due one more time."""

    id: str
    kind: str
    #: ``{"id", "kind", "fp"}`` of each item that the message shows.
    cards: list[dict[str, str]]
    #: When it went. For a due one, when it may go again.
    sent_at: datetime
    #: True for the one more message itself.
    again: bool


def _nudge(row: Any) -> Nudge:
    cards = row["cards"]
    if isinstance(cards, str):
        cards = json.loads(cards)
    return Nudge(str(row["id"]), str(row["kind"]),
                 [c for c in cards or [] if isinstance(c, dict)], row["sent_at"],
                 bool(row["again"]))


async def nudge_of(org: str, member: str, provider_message_id: str) -> Nudge | None:
    """The nudge of *member* that WhatsApp names *provider_message_id*, or None."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_NUDGE_SQL), {
            "m": member, "pm": provider_message_id})).mappings().first()
    return None if row is None else _nudge(row)


async def say_fewer(org: str, member: str, outbox_id: str) -> None:
    """Store that *member* wants fewer messages like this one."""
    async with tenant_session(org) as db:
        await db.execute(text(_FEWER_SQL), {"m": member, "id": outbox_id})


async def remind(org: str, member: str, outbox_id: str, at: datetime | None) -> bool:
    """Set when the message may go one more time, or None for never. False when
    that message was planned already."""
    async with tenant_session(org) as db:
        row = (await db.execute(text(_REMIND_SQL), {
            "m": member, "id": outbox_id, "at": at})).first()
    return row is not None


async def due_again(org: str, member: str, now: datetime) -> list[Nudge]:
    """The messages of *member* that may go one more time now, the oldest first."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_AGAIN_DUE_SQL), {
            "m": member, "now": now})).mappings().all()
    return [_nudge(r) for r in rows]


async def finish(org: str, outbox_id: str, *, state: str, regime: str | None = None,
                 reason: str | None = None, provider_message_id: str | None = None) -> bool:
    """Move a planned row to ``sent``, ``skipped`` or ``failed``."""
    async with tenant_session(org) as db:
        result: Any = await db.execute(text(_FINISH_SQL), {
            "st": state, "rg": regime, "r": reason, "pm": provider_message_id,
            "id": outbox_id})
    return bool(getattr(result, "rowcount", 0))


async def interrupts_since(org: str, member: str, since: datetime) -> int:
    """How many WhatsApp interrupts went to *member* since *since* (the
    budget). A web push row never counts."""
    async with tenant_session(org) as db:
        return int((await db.execute(text(_SENT_SINCE_SQL),
                                     {"m": member, "since": since})).scalar() or 0)


async def urgent_since(org: str, member: str, since: datetime) -> int:
    """How many urgent WhatsApp messages went to *member* since *since*."""
    async with tenant_session(org) as db:
        return int((await db.execute(text(_URGENT_SINCE_SQL),
                                     {"m": member, "since": since})).scalar() or 0)


async def brief_planned(org: str, member: str, local_date: date, key: str,
                        since: datetime) -> bool:
    """True when the day's own brief row (*key*) exists in any state, or any
    brief for *local_date* went out. *since* is the start of that morning (``_OF_DAY``). A "Send my brief now" that a closed
    window skipped has its own key, so it does not cancel the held brief of
    the day (RE-2a verification, P3)."""
    async with tenant_session(org) as db:
        return bool((await db.execute(text(_BRIEF_SQL),
                                      {"m": member, "d": local_date, "key": key,
                                       "since": since})).scalar())


@dataclass(frozen=True)
class SentRow:
    """One row that Reach sent to a member (BR-7b-1)."""

    id: str
    channel: str
    kind: str
    signal_ids: tuple[str, ...]
    sent_at: datetime


async def sent_rows(org: str, member: str, since: datetime, until: datetime,
                    *, limit: int = SENT_ROWS_MAX) -> list[SentRow]:
    """The rows in state ``sent`` that went to *member* from *since* up to
    *until*, the oldest first, :data:`SENT_ROWS_MAX` at most (BR-7b-1,
    ``core_brief.md`` §8). The caller takes *org* and *member* from its run,
    never from request input. A read: it changes no row. The pushes of email
    rules (key ``mail:``) are left out: the member asked for each one, and they
    would push the changes out of the close-out (task 6997)."""
    n = max(1, min(int(limit), SENT_ROWS_MAX))
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_SENT_ROWS_SQL), {
            "m": member, "since": since, "until": until, "n": n})).all()
    return [SentRow(id=str(r[0]), channel=str(r[1]), kind=str(r[2]),
                    signal_ids=tuple(str(s) for s in (r[3] or ())), sent_at=r[4])
            for r in rows]


async def full_brief_due(org: str, member: str, local_date: date, key: str,
                         since: datetime) -> bool:
    """True when the brief of *local_date* went out as the template and no
    row with *key*, the full brief's key, exists yet (RE-2a)."""
    async with tenant_session(org) as db:
        return bool((await db.execute(text(_FULL_DUE_SQL), {
            "m": member, "d": local_date, "key": key, "since": since})).scalar())


# ── The web push rows (WS-66 RE-9b) ─────────────────────────────────────────


@dataclass(frozen=True)
class PushRow:
    """One planned web push row that a send step claimed."""

    id: str
    member: str
    kind: str
    key: str
    local_date: date | None
    #: Seconds since the row was planned, on the database clock.
    age_s: float
    signal_ids: tuple[str, ...] = ()
    #: Seconds since the plan, also when the row waited for a later time.
    total_s: float = 0.0


async def known_keys(db: Any, keys: list[str]) -> set[str]:
    """The ones of *keys* that already hold a row, in any state."""
    return {str(k) for k in (await db.execute(text(_KNOWN_KEYS_SQL), {"keys": keys})).scalars()}


async def note_push(db: Any, member: str, *, kind: str, signal_ids: list[str], key: str,
                    body: str, reason: str, local_date: date | None) -> None:
    """Write one push row that ends at once, so its key is taken (NDG-5)."""
    await db.execute(text(_NOTE_PUSH_SQL), {
        "m": member, "k": kind, "ids": signal_ids, "key": key, "body": body,
        "r": reason, "d": local_date})


async def due_cards(org: str, member: str) -> list[str]:
    """The ids of the card rows of *member* that may go now (NDG-5)."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_DUE_CARDS_SQL),
                                 {"m": member, "lease": PUSH_LEASE_S})).all()
    return [str(r[0]) for r in rows]


async def waiting_cards(db: Any, member: str, self_id: str) -> list[tuple[str, str]]:
    """The id and the key of each other card row of *member* that may go now."""
    rows = (await db.execute(text(_DUE_CARDS_SQL),
                             {"m": member, "lease": PUSH_LEASE_S})).all()
    return [(str(r[0]), str(r[1])) for r in rows if str(r[0]) != self_id]


async def card_start(db: Any, key: str) -> tuple[datetime, date | None] | None:
    """When the cards of a member began to count as new, and the day of the last
    pass. None when no pass ran (NDG-5)."""
    got = (await db.execute(text(_START_SQL), {"key": key})).first()
    return None if got is None else (got[0], got[1])


async def touch_card_start(db: Any, key: str, day: date, *, fresh: bool) -> None:
    """Note a pass on *day*. *fresh* starts the count of new cards again."""
    await db.execute(text(_TOUCH_START_SQL), {"key": key, "d": day, "fresh": fresh})


async def mailed_signals(db: Any, member: str, ids: list[str]) -> set[str]:
    """The ones of *ids* that an email rule already pushed to *member*."""
    if not ids:
        return set()
    return {str(s) for s in (await db.execute(text(_MAILED_SQL),
                                              {"m": member, "ids": ids})).scalars()}


async def expire_cards(org: str) -> None:
    """End each card row that no pass read for a day (NDG-5)."""
    async with tenant_session(org) as db:
        await db.execute(text(_EXPIRE_CARDS_SQL), {"lease": PUSH_LEASE_S})


async def window_ends(db: Any, member: str, window: timedelta, *,
                      self_id: str) -> datetime | None:
    """The end of the batch window of *member*, or None when no other interrupt
    push went inside it (NDG-5, D-RE-4). *self_id* is the caller's own row."""
    got = (await db.execute(text(_WINDOW_ENDS_SQL), {
        "m": member, "w": window.total_seconds(), "self": self_id,
        "lease": PUSH_LEASE_S})).scalar()
    return got if isinstance(got, datetime) else None


async def wait_push(db: Any, outbox_id: str, until: datetime) -> None:
    """Give a claimed row back until *until*, in the transaction of the claim."""
    await db.execute(text(_WAIT_SQL), {"id": outbox_id, "until": until})


async def join_pushes(db: Any, outbox_id: str, signal_ids: list[str],
                      others: list[str]) -> None:
    """The claimed row takes *signal_ids*, and the rows *others* end: the one
    push takes their place."""
    await db.execute(text(_JOIN_SQL), {"id": outbox_id, "ids": signal_ids})
    if others:
        await db.execute(text(_CLOSE_JOINED_SQL), {"ids": others})


async def held_card_member(org: str, outbox_id: str) -> str | None:
    """The member of a held row when a pause holds a card row of theirs, or None."""
    async with tenant_session(org) as db:
        got = (await db.execute(text(_HELD_CARD_MEMBER_SQL), {"id": outbox_id})).scalar()
    return None if got is None else str(got)


async def plan_push(db: Any, member: str, *, kind: str, signal_ids: list[str], key: str,
                    body: str, local_date: date | None,
                    not_before: datetime | None = None) -> str | None:
    """Insert one planned web push on *db*, the caller's own session of the
    bound tenant, in the caller's transaction. Answers its id, or None when
    the key already exists, so one step plans one push. None also after a purge
    of the member. With *not_before* the
    push waits until then, and its age starts there (task 7002)."""
    row = (await db.execute(text(_PLAN_PUSH_SQL), {
        "m": member, "k": kind, "ids": signal_ids, "key": key, "body": body,
        "d": local_date, "nb": not_before})).first()
    return None if row is None else str(row[0])


async def pushes_counted(db: Any, member: str, *, kind: str, local_date: date,
                         self_id: str, mail: bool = False) -> int:
    """How many pushes of *kind* count against its cap for *member* on
    *local_date*: the ones sent, and the ones that another send step holds
    now. *self_id* is the caller's own row. *mail* counts the pushes of email
    rules only, and else they are left out. Read on *db*, the caller's
    session."""
    return int((await db.execute(text(_PUSHES_COUNTED_SQL), {
        "m": member, "k": kind, "d": local_date, "self": self_id, "mail": mail,
        "lease": PUSH_LEASE_S})).scalar() or 0)


async def mail_pushes_taken(db: Any, member: str, *, local_date: date, key: str) -> int:
    """How many pushes of email rules *member* has on *local_date*, sent or
    planned, without the one of *key*. ``mail_push.plan`` reads it, so the
    History of a rule can say that the cap held a mail."""
    return int((await db.execute(text(_MAIL_TAKEN_SQL), {
        "m": member, "d": local_date, "key": key})).scalar() or 0)


async def planned_pushes(org: str, *, limit: int) -> list[tuple[str, str]]:
    """The id and the kind of the planned push rows of *org* that no send step
    holds, one member after another, the oldest first. Each ``due_summary`` row
    comes after every reminder row, and each ``groups_summary`` row after those."""
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_PLANNED_PUSHES_SQL),
                                 {"n": limit, "lease": PUSH_LEASE_S})).all()
    return [(str(r[0]), str(r[1])) for r in rows]


async def claim_push[T](org: str, outbox_id: str,
                        read: Callable[[Any, PushRow], Awaitable[T]]) -> tuple[PushRow, T] | None:
    """Claim one planned push row of *org*, then run *read* on the same
    session, in the same transaction. Answers the row and what *read* gave,
    or None when the row is gone, is finished, or another send step holds it.

    The claim waits for any other claim of the same member to commit, so the
    count of a cap in *read* sees it. A *read* that raises rolls the claim
    back, and the row stays planned."""
    async with tenant_session(org) as db:
        got = (await db.execute(text(_CLAIM_PUSH_SQL),
                                {"id": outbox_id, "lease": PUSH_LEASE_S})).first()
        if got is None:
            return None
        row = PushRow(id=str(got[0]), member=str(got[1]), kind=str(got[2]),
                      key=str(got[3]), local_date=got[4], age_s=float(got[5] or 0),
                      signal_ids=tuple(str(s) for s in got[6] or ()),
                      total_s=float(got[7] or 0))
        await lock_member(db, row.member)
        facts = await read(db, row)
    return row, facts


async def lock_member(db: Any, member: str) -> None:
    """Hold the push lock of *member* until the transaction of *db* ends."""
    await db.execute(text(_MEMBER_LOCK_SQL), {"m": member})


async def hold_push(db: Any, outbox_id: str, until: datetime) -> None:
    """Hold a claimed row until *until*, the end of a pause. It runs in the
    transaction of the claim, under the lock of the member."""
    await db.execute(text(_HOLD_SQL), {"id": outbox_id, "until": until})


async def move_held(db: Any, member: str, until: datetime | None) -> None:
    """Give each held row of *member* the new end of the pause. None is a
    resume: the rows are due now, on the clock of the database."""
    await db.execute(text(_MOVE_HELD_SQL), {"m": member, "until": until})


async def held_member(db: Any, outbox_id: str) -> str | None:
    """The member of a held row, or None when the row is no longer held."""
    got = (await db.execute(text(_HELD_MEMBER_SQL), {"id": outbox_id})).scalar()
    return None if got is None else str(got)


async def held_pushes(db: Any, member: str) -> list[PushRow]:
    """The rows that a pause holds for *member*, the oldest first. The age of
    each one starts at the end of the pause."""
    rows = (await db.execute(text(_HELD_LIST_SQL), {"m": member})).all()
    return [PushRow(id=str(r[0]), member=str(r[1]), kind=str(r[2]), key=str(r[3]),
                    local_date=r[4], age_s=float(r[6] or 0), signal_ids=tuple(str(s) for s in r[5] or ()))
            for r in rows]


async def close_held(db: Any, ids: list[str]) -> None:
    """End the held rows *ids*: their one batch takes their place."""
    await db.execute(text(_CLOSE_HELD_SQL), {"ids": ids})


async def release_push(org: str, outbox_id: str, *, reason: str) -> bool:
    """End a claim and keep the row planned, with *reason*. A later tick
    sends it again."""
    async with tenant_session(org) as db:
        result: Any = await db.execute(text(_RELEASE_PUSH_SQL),
                                       {"r": reason, "id": outbox_id})
    return bool(getattr(result, "rowcount", 0))


async def finish_push(org: str, outbox_id: str, *, state: str, reason: str | None = None,
                      then: Callable[[Any], Awaitable[Any]] | None = None) -> bool:
    """Move a planned push row to ``sent``, ``skipped`` or ``failed``. When
    the row moved, run *then* on the same session, in the same transaction:
    the reminder's ledger row of the delivery. Answers True when the row
    moved."""
    async with tenant_session(org) as db:
        result: Any = await db.execute(text(_FINISH_PUSH_SQL),
                                       {"st": state, "r": reason, "id": outbox_id})
        moved = bool(getattr(result, "rowcount", 0))
        if moved and then is not None:
            await then(db)
    return moved
