"""WS-WB WB-1a — the org numbers of the webhook: the event ledger and its sweep.

Spec: ``project-docs/specs/whatsapp_bots.md`` §6.2, §6.4 and §8.

An org number is a ``wa_accounts`` row with ``owner_kind = 'org'`` and no
``user_id`` (migration ``*_wa_org_numbers_event_ledger.sql``). The webhook
(``transport/webhook.py`` ``_ingest_number``) resolves the number, binds its
org and reads ``owner_kind``. For an org row it calls :func:`ingest` inside
the same bound transaction, and it runs no post-sync hook.

The rules here:

* **Dark by default.** ``WHATSAPP_BOTS_ORGS`` is the one switch, and
  :func:`bots_enabled` is its one reader. Off for the org, :func:`ingest`
  writes nothing and logs one line, and the webhook answers 200.
* **One ledger row for each event.** ``INSERT ... ON CONFLICT DO NOTHING`` on
  the global ``UNIQUE (provider, event_id)``, never ``DO UPDATE``: under FORCE
  RLS the row of the conflict can belong to another org. A replay inserts no
  row, so it writes no message.
* **The event id carries the number** (§6.4): ``<phone_number_id>:<wamid>``,
  and ``<phone_number_id>:<wamid>:<status>`` for a status.
* **A message** row stays ``received``. The hand-over consumer of WB-5b
  (``org_handover.py``) takes it. **A status** and **an echo** apply at once, so they end ``done``.
  A status moves forward only (``persist.status_moves_forward``). An echo
  writes no ``wa_messages`` row (§6.3).
* **No coexistence import.** A ``history`` or ``smb_app_state_sync`` change
  of an org number writes no message, no contact and no ledger row. FO-37
  owns it.
* **A sender with no phone** (a business-scoped user id only). Its chat keys
  on that user id, and no contact row is written. A message with no sender
  id at all gets an ``ignored`` ledger row and no message. So such a message
  never fails the batch, never loses the other messages, and never makes a
  contact for each message. Task 4634 adds ``wa_contacts.provider_user_id``.
* **Retention.** :func:`sweep_once` deletes rows older than 14 days in each
  organization, bound in turn. Meta sends a webhook again for up to 7 days.
  It repeats the delete of one org until a batch deletes fewer rows than its
  size, with a cap on the batches of one pass (WB-1b).

WS-WB WB-1b (task 4634, §9.7 and §14.3) adds the account events and the
contact with no phone:

* **An account event** (``message_template_status_update``,
  ``phone_number_quality_update``, ``account_update``) names no phone number
  id. The webhook resolves its account id with ``wa_org_accounts_for_waba_id``,
  binds the one org, and calls :func:`apply_account_events`. Each change
  writes one ledger row with ``account_id`` NULL, or the one number that it
  names, and the state applies in the same transaction.
* **The order.** Each state keeps the time of its event (``entry.time``). An
  UPDATE changes a state only when its event is newer, so a late event
  changes nothing. Its ledger row ends ``ignored`` with ``stale_or_no_row``.
* **An unknown shape** writes no state: the ledger row ends ``ignored`` with
  a short code, and the batch goes on.
* **A contact with no phone** (``contacts[].user_id`` only) is one
  ``wa_contacts`` row for each user id: the upsert keys on
  ``UNIQUE (account_id, provider_user_id)``, so a second message makes no
  second row.

WS-WB WB-1c (task 4635, §14.3) adds the early status. A batch with a status
takes the one outbound lock of its account before it writes. A status
with no message row stays ``received`` with ``error_code`` ``no_message``,
and the send of ``org_send.py`` applies it after its INSERT, under the same
lock (:func:`apply_early_statuses`).

WS-WB WB-5b (task 2656, §14.3) adds the ledger writes of the hand-over
consumer (``org_handover.py``). This module stays the ONE writer of
``wa_event``, and the consumer holds no SQL on it:

* :func:`open_message_events` reads the oldest ``received`` message rows of
  the bound org.
* :func:`held_message_events` reads the rows that wait for their chat
  (WB-46b-2), and :func:`hold_message_event` makes a row wait.
* :func:`move_message_event` ends a row from ``received`` in one conditional
  UPDATE, or claims it as ``running`` with ``reply_due``. False means that
  another sweep took the row first.
* :func:`finish_reply` ends a claimed row after the send. It matches only
  ``running`` with ``reply_due``.
* :func:`end_stale_replies` ends a claimed row older than
  :data:`STALE_REPLY_MINUTES` as ``failed`` with ``reply_unsure``, and it sends
  nothing.
* :func:`note_consumer_error` adds 1 to ``tries`` of a row whose transaction
  raised. On the third try the row ends ``failed`` with ``consumer_error``.

WS-WB WB-46a (task 5116, §14.3 WB-46) adds the ledger writes of rule 5a, the
start of a workflow:

* :func:`move_message_event` also claims a row as ``running`` with
  ``flow_due``, before the one ``dispatch_event`` call.
* :func:`flow_starts` counts the flow starts of one number in 24 hours, for
  the cap of rule 5a.
* :func:`end_flow` ends a row in ``running`` with ``flow_due``: ``done`` with
  ``to_flow`` after a start, or the end of the fallback.
* :func:`claim_flow_fallback` is the first write of the fallback
  transaction. It matches only ``running`` with ``flow_due``.
* :func:`end_stale_replies` also ends a row that stays ``running`` with
  ``flow_due`` for :data:`STALE_FLOW_MINUTES`, as ``failed`` with
  ``flow_stale``.

The ledger holds no message text, and no log line here holds one.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from acb_common import get_logger, get_settings
from gateway.db import get_db, tenant_session
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_events")

#: The provider of every ledger row that WB-1a writes.
PROVIDER = "cloud_api"
#: A row older than this many days goes at the next sweep (§6.4).
RETENTION_DAYS = 14
#: The most rows that one sweep deletes in one org.
PRUNE_BATCH = 5000
#: The most batches that one pass deletes in one org. The next pass goes on.
PRUNE_MAX_BATCHES = 50
#: The time between two sweeps, in seconds.
SWEEP_EVERY_S = 3600
#: The longest event id that the CHECK of the table takes.
_MAX_EVENT_ID = 512
#: The longest business-scoped user id that a chat key takes.
_MAX_USER_ID = 128


# ── The switch ──────────────────────────────────────────────────────────────


def _parse_orgs(raw: str) -> frozenset[str]:
    """The ids in *raw*, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def bots_on_for_any_org() -> bool:
    """True when ``WHATSAPP_BOTS_ORGS`` names any org, or ``*``. The webhook
    reads it before the resolver, so a dark server opens no read for an
    account event. The same parse as :func:`bots_enabled`."""
    return bool(_parse_orgs(str(get_settings().whatsapp_bots_orgs or "")))


def bots_enabled(organization_id: str | None) -> bool:
    """True when ``WHATSAPP_BOTS_ORGS`` holds *organization_id*, or ``*``.

    The one reader of the flag. It reads the settings on each call, so a
    SIGHUP reload applies a change. Empty, the default, is off for each org.
    """
    if not organization_id:
        return False
    orgs = _parse_orgs(str(get_settings().whatsapp_bots_orgs or ""))
    return "*" in orgs or str(organization_id).strip().lower() in orgs


def channel_events_enabled(organization_id: str | None) -> bool:
    """True when ``WHATSAPP_CHANNEL_EVENTS_ORGS`` holds *organization_id*, or
    ``*`` (WB-46a, §14.3 WB-46).

    The one reader of the flag. The hand-over consumer reads it before rule
    5a, and the workflow catalog reads it before it serves the topic
    ``channel.message``. It reads the settings on each call, so a SIGHUP
    reload applies a change. Empty, the default, is off for each org. A run
    also needs :func:`bots_enabled` and ``WORKFLOW_UNATTENDED_ORGS``.
    """
    if not organization_id:
        return False
    orgs = _parse_orgs(str(get_settings().whatsapp_channel_events_orgs or ""))
    return "*" in orgs or str(organization_id).strip().lower() in orgs


# ── The owner of a number ───────────────────────────────────────────────────

_OWNER_KIND_SQL = "SELECT owner_kind FROM wa_accounts WHERE id = :id"


async def is_org_account(db: Any, account_id: str) -> bool:
    """True when the account is an org number. *db* is bound to its org."""
    row = (await db.execute(text(_OWNER_KIND_SQL), {"id": account_id})).fetchone()
    return row is not None and getattr(row, "owner_kind", None) == "org"


# ── The event ids ───────────────────────────────────────────────────────────


def _bounded(event_id: str, phone_number_id: str) -> str:
    """The id as it is, or a hash of it when it is longer than the CHECK."""
    if len(event_id) <= _MAX_EVENT_ID:
        return event_id
    digest = hashlib.sha256(event_id.encode("utf-8")).hexdigest()
    return f"{phone_number_id[:64]}:sha256:{digest}"


def message_event_id(phone_number_id: str, wamid: str) -> str:
    """``<phone_number_id>:<wamid>``, for a message and for an echo."""
    return _bounded(f"{phone_number_id}:{wamid}", phone_number_id)


def status_event_id(phone_number_id: str, wamid: str, status: str) -> str:
    """``<phone_number_id>:<wamid>:<status>``, for a delivery status."""
    return _bounded(f"{phone_number_id}:{wamid}:{status}", phone_number_id)


# ── The ledger write ────────────────────────────────────────────────────────

# `organization_id` takes its DEFAULT from the bound `app.tenant_id`, and the
# policy's WITH CHECK holds it to that org.
_EVENT_INSERT_SQL = """INSERT INTO wa_event
    (account_id, provider, event_id, kind, state, error_code)
  VALUES (:account_id, :provider, :event_id, :kind, :state, :error_code)
  ON CONFLICT (provider, event_id) DO NOTHING
  RETURNING id"""


async def _record(
    db: Any, account_id: str, event_id: str, kind: str, state: str,
    error_code: str | None = None,
) -> bool:
    """Insert one ledger row. True when it is new, False on a repeat."""
    row = (await db.execute(text(_EVENT_INSERT_SQL), {
        "account_id": account_id, "provider": PROVIDER, "event_id": event_id,
        "kind": kind, "state": state, "error_code": error_code,
    })).fetchone()
    return row is not None


def _with_sender_key(msg: Any) -> Any | None:
    """The message with a chat key, or None when it names no sender.

    A message from a user who shows no phone number carries a
    business-scoped user id in ``from_user_id`` or ``user_id`` (§17). Its
    chat then keys on that id. The sender phone stays empty, so no reader
    takes the id for a phone, and the persist path writes no contact.
    """
    if msg.wa_chat_id:
        return msg
    raw = msg.raw if isinstance(msg.raw, dict) else {}
    for key in ("from_user_id", "user_id"):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            return dataclasses.replace(msg, wa_chat_id=value.strip()[:_MAX_USER_ID])
    return None


async def ingest(
    db: Any, *, account_id: str, organization_id: str, phone_number_id: str,
    result: Any,
) -> dict[str, int] | None:
    """Write the ledger rows and the messages of one org number's batch.

    *db* is the webhook's one session, bound to *organization_id*, so the
    ledger rows and the messages commit together or not at all. Returns the
    counts, or None when the org is not on ``WHATSAPP_BOTS_ORGS``. Then it
    writes nothing.
    """
    from whatsapp_ingestion.persist import persist_sync_result
    from whatsapp_ingestion.providers.base import SyncResult

    history = sum(1 for m in result.messages if m.from_history)
    if not bots_enabled(organization_id):
        _log.info("whatsapp.org_number.dark", account_id=account_id,
                  messages=len(result.messages), statuses=len(result.statuses))
        return None

    counts = {"messages": 0, "echoes": 0, "statuses": 0, "repeats": 0,
              "ignored": 0, "early": 0}
    # WB-1c: the ONE outbound lock of the account, BEFORE the first write of
    # the batch, when the batch holds a status. So a send that waits on it
    # never waits on a row that this batch wrote. One lock for each account
    # also bounds the lock table, whatever the size of the batch (F7).
    if any(s.wa_message_id for s in result.statuses):
        await lock_outbound(db, account_id)
    messages: list[Any] = []
    for msg in result.messages:
        if msg.from_history or not msg.wa_message_id:
            continue
        event_id = message_event_id(phone_number_id, msg.wa_message_id)
        if msg.is_echo:
            # A staff reply from the phone app: a ledger row, no message row.
            if await _record(db, account_id, event_id, "echo", "done"):
                counts["echoes"] += 1
            else:
                counts["repeats"] += 1
            continue
        keyed = _with_sender_key(msg)
        if keyed is None:
            if await _record(db, account_id, event_id, "message", "ignored",
                             "no_sender"):
                counts["ignored"] += 1
            else:
                counts["repeats"] += 1
            continue
        if await _record(db, account_id, event_id, "message", "received"):
            messages.append(keyed)
            counts["messages"] += 1
        else:
            counts["repeats"] += 1

    statuses = await _record_statuses(
        db, account_id, phone_number_id, result.statuses, counts)

    # The one persist path. A status moves forward only there. The batch
    # holds no history, no address-book change and no import progress.
    await persist_sync_result(db, account_id, SyncResult(
        messages=messages, statuses=statuses, contacts=list(result.contacts),
        phone_number_id=phone_number_id))
    # WB-1b: the persist path writes no contact with no phone. An org number
    # keeps it by its business-scoped user id, one row for each id.
    await upsert_user_id_contacts(db, account_id, result.contacts)

    if history or result.contact_changes or result.history_progress:
        _log.info("whatsapp.org_number.coexistence_skipped",
                  account_id=account_id, history_messages=history,
                  contact_changes=len(result.contact_changes),
                  history_progress=len(result.history_progress))
    return counts


# ── The early status (WB-1c, §14.3) ─────────────────────────────────────────
#
# Meta can send the status of a message before the send commits its
# `wa_messages` row. `persist.apply_status` then changes nothing, in silence.
# So the webhook and the send take one transaction lock for each account:
# `hashtextextended('wa_out:' || account_id, 0)`. Under it the webhook checks
# for the row. With no row it keeps the status as a `received`
# ledger row with `EARLY_STATUS_CODE`, and the send applies that row after its
# INSERT, under the same lock. Each order applies the status once.

#: The `error_code` of a status that came before its message row.
EARLY_STATUS_CODE = "no_message"

_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"
_MESSAGE_EXISTS_SQL = """SELECT 1 FROM wa_messages
  WHERE account_id = :account_id AND wa_message_id = :wamid LIMIT 1"""


def outbound_lock_key(account_id: Any) -> str:
    """``wa_out:<account_id>``, the text of the outbound lock of one org
    number. Pure."""
    return f"wa_out:{str(account_id).strip().lower()}"


async def lock_outbound(db: Any, account_id: Any) -> None:
    """Take the ONE outbound lock of *account_id*. It ends with the
    transaction of *db*.

    One lock for each account, never one for each message (F7). A batch of
    any size then takes one slot of the shared lock table, and no two
    holders can take two locks in two orders.
    """
    await db.execute(text(_LOCK_SQL), {"key": outbound_lock_key(account_id)})


def capture_lock_key(account_id: Any) -> str:
    """``wa_cap:<account_id>``, the text of the capture lock of one org
    number (WB-5b, the daily cap). Pure."""
    return f"wa_cap:{str(account_id).strip().lower()}"


async def lock_capture(db: Any, account_id: Any) -> None:
    """Take the ONE capture lock of *account_id*. It ends with the
    transaction of *db*.

    The hand-over consumer takes it before it counts the captures of one org
    number and makes the task, so two processes cannot both pass the daily
    cap. Only the consumer takes it. The lock order of the consumer is the
    chat row, then this lock, then the project row. The webhook and the send
    take the outbound lock and then a chat row, and never this lock, so no
    cycle can form (``whatsapp_bots.md`` §14.3, "The daily cap").
    """
    await db.execute(text(_LOCK_SQL), {"key": capture_lock_key(account_id)})


async def _message_exists(db: Any, account_id: str, wamid: str) -> bool:
    row = (await db.execute(text(_MESSAGE_EXISTS_SQL),
                            {"account_id": account_id, "wamid": wamid})).fetchone()
    return row is not None


def status_rank(word: str) -> int:
    """The rank of a ``delivery_status`` word, from the one table of
    ``persist.status_moves_forward``. Pure."""
    from whatsapp_ingestion.persist import _STATUS_RANK

    return _STATUS_RANK.get(word, 0)


def status_words() -> frozenset[str]:
    """Each ``delivery_status`` word that the webhook writes in a status
    event id. The send looks for exactly these ids."""
    from whatsapp_ingestion.providers.webhook import _DELIVERY_STATUSES

    return frozenset(_DELIVERY_STATUSES.values())


# The early row takes `clock_timestamp()`, not the transaction time, so two
# statuses of one batch keep the order of the payload (F8).
_EARLY_INSERT_SQL = """INSERT INTO wa_event
    (account_id, provider, event_id, kind, state, error_code, received_at)
  VALUES (:account_id, :provider, :event_id, 'status', 'received', :error_code,
          clock_timestamp())
  ON CONFLICT (provider, event_id) DO NOTHING
  RETURNING id"""

_EARLY_SQL = """SELECT id, event_id, received_at FROM wa_event
  WHERE provider = :provider AND account_id = :account_id
    AND event_id = ANY(CAST(:ids AS text[]))
    AND kind = 'status' AND state = 'received' AND error_code = :code
  FOR UPDATE"""
_EARLY_DONE_SQL = """UPDATE wa_event SET state = 'done', error_code = NULL,
    updated_at = now()
  WHERE id = :id"""


async def apply_early_statuses(
    db: Any, *, account_id: str, phone_number_id: str, wamid: str,
) -> int:
    """Apply each status that came before the row of *wamid*. Returns the count.

    The caller holds the outbound lock of the account and has written the row in
    the transaction of *db*. The ids are exact (``status_event_id``), with no
    ``LIKE``. Each status moves forward only, in the order it came.
    """
    from whatsapp_ingestion.persist import apply_status
    from whatsapp_ingestion.providers.base import WhatsAppStatus

    words = {status_event_id(phone_number_id, wamid, w): w for w in status_words()}
    rows = (await db.execute(text(_EARLY_SQL), {
        "provider": PROVIDER, "account_id": account_id,
        "ids": sorted(words), "code": EARLY_STATUS_CODE,
    })).fetchall()
    # The order it came (F8), as the live path applies a batch. A tie, which
    # only a clock of too coarse a step can give, goes by the rank of
    # `persist.status_moves_forward`, so the result is the same each time.
    rows = sorted(rows, key=lambda r: (r.received_at, status_rank(words[r.event_id])))
    for row in rows:
        await apply_status(db, account_id, WhatsAppStatus(
            wa_message_id=wamid, status=words[row.event_id]))
        await db.execute(text(_EARLY_DONE_SQL), {"id": row.id})
    return len(rows)


async def _record_statuses(
    db: Any, account_id: str, phone_number_id: str, batch: Any,
    counts: dict[str, int],
) -> list[Any]:
    """Write the ledger row of each status. Returns the statuses to apply.

    The caller holds the outbound lock of the account (WB-1c). A status of a
    message with no row yet stays ``received`` with ``no_message``.
    """
    from whatsapp_ingestion.providers.webhook import normalize_delivery_status

    statuses: list[Any] = []
    for status in batch:
        if not status.wa_message_id:
            continue
        value = normalize_delivery_status(status.status)
        word = value or (str(status.status or "").strip().lower()[:32] or "unknown")
        event_id = status_event_id(phone_number_id, status.wa_message_id, word)
        if value is None:
            if await _record(db, account_id, event_id, "status", "ignored",
                             "unknown_status"):
                counts["ignored"] += 1
            else:
                counts["repeats"] += 1
            continue
        if not await _message_exists(db, account_id, status.wa_message_id):
            # WB-1c: the send has not committed its row yet. The status
            # waits in the ledger, and the send applies it after its INSERT.
            # A row count is no test here: `_STATUS_UPDATE` also matches no
            # row for a status that moves back.
            early = (await db.execute(text(_EARLY_INSERT_SQL), {
                "account_id": account_id, "provider": PROVIDER,
                "event_id": event_id, "error_code": EARLY_STATUS_CODE,
            })).fetchone()
            if early is not None:
                counts["early"] += 1
            else:
                counts["repeats"] += 1
            continue
        if await _record(db, account_id, event_id, "status", "done"):
            statuses.append(status)
            counts["statuses"] += 1
        else:
            counts["repeats"] += 1
    return statuses


# ── A contact with no phone (WB-1b) ─────────────────────────────────────────

_USER_CONTACT_UPSERT = """INSERT INTO wa_contacts
    (id, account_id, phone_number, provider_user_id, display_name)
  VALUES (:id, :account_id, NULL, :user_id, :display_name)
  ON CONFLICT (account_id, provider_user_id) DO UPDATE SET
    display_name = COALESCE(NULLIF(EXCLUDED.display_name, ''),
                            wa_contacts.display_name),
    updated_at = now()"""


async def upsert_user_id_contact(db: Any, account_id: str, contact: Any) -> bool:
    """One row for a contact that shows only a user id. True when it wrote.

    A contact with a phone number takes the persist path, keyed on the phone,
    and this writes nothing for it. So no row holds a phone and a user id in
    WB-1b, and the two keys never meet in one INSERT.
    """
    if getattr(contact, "phone_number", "") or getattr(contact, "wa_id", ""):
        return False
    user_id = str(getattr(contact, "provider_user_id", "") or "").strip()
    if not user_id or len(user_id) > _MAX_USER_ID:
        return False
    await db.execute(text(_USER_CONTACT_UPSERT), {
        "id": str(uuid4()), "account_id": account_id, "user_id": user_id,
        "display_name": str(getattr(contact, "name", "") or "")[:200],
    })
    return True


async def upsert_user_id_contacts(db: Any, account_id: str, contacts: Any) -> int:
    """:func:`upsert_user_id_contact` for each contact. Returns the writes."""
    written = 0
    for contact in contacts or ():
        written += await upsert_user_id_contact(db, account_id, contact)
    return written


# ── Account events (WB-1b) ──────────────────────────────────────────────────

#: Each account field of §9.7 that WB-1b applies, and its ledger kind. The
#: names are [V] in §17 of the spec, read in Meta's webhook reference.
ACCOUNT_FIELDS: dict[str, str] = {
    "message_template_status_update": "template",
    "phone_number_quality_update": "quality",
    "account_update": "account",
}

#: Meta's template events, and the `wa_templates.meta_status` of each. Every
#: other event sets no status. LOCKED stops an edit, not a send. UNARCHIVED
#: "restores the previous status", and the event does not say which one, so
#: it sets none: the row stays `archived` until the template sync of WB-3
#: reads the status from Meta (WB-1b F6). The org send function
#: (`org_send.py`, WB-1c) sends a template only when its status is `approved`.
TEMPLATE_STATUS: dict[str, str] = {
    "APPROVED": "approved", "REINSTATED": "approved",
    "PENDING": "pending", "IN_APPEAL": "pending",
    "REJECTED": "rejected", "PAUSED": "paused", "DISABLED": "disabled",
    "ARCHIVED": "archived", "DELETED": "deleted", "PENDING_DELETION": "deleted",
}

#: Meta's account events, and the `wa_accounts.account_state` of each.
#: DISABLED_UPDATE reads `ban_info.waba_ban_state` (BAN_STATE). Every other
#: event, such as ACCOUNT_VIOLATION, sets no state.
ACCOUNT_STATE: dict[str, str] = {
    "ACCOUNT_DELETED": "deleted",
    "ACCOUNT_RESTRICTION": "restricted",
    "ACCOUNT_OFFBOARDED": "offboarded",
    "ACCOUNT_RECONNECTED": "active",
    "PARTNER_REMOVED": "disconnected",
    "PARTNER_APP_UNINSTALLED": "disconnected",
}
BAN_STATE: dict[str, str] = {
    "DISABLE": "disabled", "REINSTATE": "active",
    "SCHEDULE_FOR_DISABLE": "scheduled_for_disable",
}

#: An event word of Meta: capitals and underscores, as each page shows.
_EVENT_WORD = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
#: The oldest and the newest event time that the parser takes, in seconds.
_MIN_EVENT_TS = 1_000_000_000
_MAX_EVENT_TS = 4_000_000_000


@dataclasses.dataclass(frozen=True)
class AccountChange:
    """One change of an account field, as the webhook split it. *time* is
    ``entry.time``, as Meta sent it."""
    field: str
    value: Any
    time: Any


@dataclasses.dataclass(frozen=True)
class _Plan:
    """What one change does: a state to set, or the code of why it sets none."""
    kind: str
    sql: str | None = None
    params: dict[str, Any] = dataclasses.field(default_factory=dict)
    display_digits: str | None = None
    error_code: str | None = None
    #: True for a state of LAPSE_STATES: the change also clears the claim.
    lapse: bool = False


def account_event_id(waba_id: str, change: AccountChange) -> str:
    """``<waba_id>:<field>:<sha256 of the time and the value>`` (§6.4). A
    repeat of one body gives the same id."""
    body = json.dumps({"time": change.time, "value": change.value},
                      sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return _bounded(f"{waba_id}:{change.field}:{digest}", waba_id)


_ASCII_DIGITS = re.compile(r"[0-9]{1,20}")


def _digit_id(value: Any) -> str | None:
    """An id of ASCII digits, from a str or an int, or None. Pure."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        value = str(value)
    if isinstance(value, str) and _ASCII_DIGITS.fullmatch(value):
        return value
    return None


def target_account_id(entry_id: Any, value: Any) -> str | None:
    """The WhatsApp Business Account that one account change names. Pure.

    Meta's ``account_update`` page (read 2026-12-01) shows two shapes. Most
    events name the account in ``entry.id``. A partner event
    (``PARTNER_ADDED``, ``PARTNER_REMOVED``, ``PARTNER_APP_INSTALLED``,
    ``PARTNER_APP_UNINSTALLED``, ``AD_ACCOUNT_LINKED``, ``MM_LITE_TERMS_SIGNED``)
    names it in ``value.waba_info.waba_id``, and ``entry.id`` is then the
    partner's business id. So a value with ``waba_info`` routes by its
    ``waba_id`` only, and never by ``entry.id``. A ``waba_info`` with no digit
    ``waba_id`` names no account, and the change goes nowhere.

    Either id is a value of a body that Meta signed, so neither is more
    trusted than the other. Each id still reaches an org only through the
    resolver of VERIFIED org rows, and only when the rows name one org.
    """
    if isinstance(value, dict) and "waba_info" in value:
        info = value.get("waba_info")
        return _digit_id(info.get("waba_id")) if isinstance(info, dict) else None
    return _digit_id(entry_id)


def event_time(raw: Any) -> datetime | None:
    """``entry.time`` as a UTC time, or None for a value that is not a sane
    Unix time in seconds. Only ASCII digits count: ``"²"`` is a digit to
    ``str.isdigit`` and not to ``int`` (WB-1b F4). Pure."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, str):
        raw = raw.strip()
        if not _ASCII_DIGITS.fullmatch(raw):
            return None
        raw = int(raw)
    if not isinstance(raw, int) or not _MIN_EVENT_TS <= raw <= _MAX_EVENT_TS:
        return None
    return datetime.fromtimestamp(raw, tz=UTC)


def _word(value: Any) -> str | None:
    return value if isinstance(value, str) and _EVENT_WORD.fullmatch(value) else None


def _digits_of(value: Any) -> str | None:
    """The ASCII digits of a display number, or None when it names none."""
    if not isinstance(value, str):
        return None
    digits = "".join(ch for ch in value if "0" <= ch <= "9")
    return digits[:32] or None


def _text(value: Any, limit: int) -> str | None:
    """A short text that Postgres takes, or None: no NUL byte, no control
    character, not empty, and not longer than *limit* (WB-1b F4). Pure."""
    if not isinstance(value, str) or not value or len(value) > limit:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    try:
        # A lone surrogate (U+D800) is a str that no UTF-8 encoder takes.
        value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    return value


def language_key(value: str) -> str:
    """One form of a template language: ``en-US``, ``en_US`` and ``en_us``
    give ``en_us`` (WB-1b F2). Pure. ``_TEMPLATE_SQL`` takes the same form of
    the stored value."""
    return value.strip().replace("-", "_").lower()


# The rows of the resolved account in the bound org. RLS holds the org, and
# the id list holds the verified org rows that the resolver returned.
_TARGET = """a.id = ANY(CAST(:ids AS uuid[]))
             AND a.owner_kind = 'org' AND a.waba_verified_at IS NOT NULL"""
_DIGITS = """(CAST(:digits AS text) IS NULL
              OR regexp_replace(COALESCE(a.phone_number, ''), '[^0-9]', '', 'g')
                 = CAST(:digits AS text))"""

_QUALITY_SQL = f"""UPDATE wa_accounts a
   SET quality_event = :word, quality_event_at = :at, updated_at = now()
 WHERE {_TARGET} AND {_DIGITS}
   AND (a.quality_event_at IS NULL OR a.quality_event_at < :at)"""

#: The states that mean "this org lost the account" (review 2). The claim
#: lapses: `waba_verified_at` goes NULL, so the resolver stops answering and
#: another org may verify the account. `disconnected` is PARTNER_REMOVED and
#: PARTNER_APP_UNINSTALLED: the account no longer shares itself with our app.
#: `deleted` is ACCOUNT_DELETED. Not a lapse: `offboarded` (a device change,
#: and ACCOUNT_RECONNECTED follows), `disabled`, `scheduled_for_disable` and
#: `restricted` (Meta acts on the account, and the org still holds it).
LAPSE_STATES = frozenset({"disconnected", "deleted"})

# The state keeps its own order: only a newer event changes it.
_ACCOUNT_SQL = f"""UPDATE wa_accounts a
   SET account_state = :state, account_state_at = :at, updated_at = now()
 WHERE {_TARGET} AND {_DIGITS}
   AND (a.account_state_at IS NULL OR a.account_state_at < :at)"""

# The claim keeps another order (delta review C): a lapse clears it when the
# lapse is not older than the claim, whatever the state order says. Meta's
# time is whole seconds, and now() has microseconds, so the claim compares
# at the whole second: a loss in the same second as the connect lapses, and
# clearing fails closed. A connect after the lapse sets a newer claim, so a
# replay of the old lapse clears nothing. No event ever sets the claim.
_LAPSE_SQL = f"""UPDATE wa_accounts a
   SET waba_verified_at = NULL, updated_at = now()
 WHERE {_TARGET} AND {_DIGITS}
   AND date_trunc('second', a.waba_verified_at) <= :at"""


_TEMPLATE_SQL = f"""UPDATE wa_templates t
   SET meta_status = :state, meta_status_at = :at, updated_at = now()
  FROM wa_accounts a
 WHERE t.account_id = a.id AND {_TARGET}
   AND t.name = :name
   AND lower(replace(btrim(t.language), '-', '_')) = :language
   AND (t.meta_status_at IS NULL OR t.meta_status_at < :at)"""


def plan_account_change(waba_id: str, change: AccountChange) -> _Plan:
    """What one change does, from its shape alone. Pure.

    It never guesses. A field, an event or a value that Meta's pages do not
    name gives a plan with an ``error_code`` and no SQL.
    """
    kind = ACCOUNT_FIELDS.get(change.field)
    if kind is None:
        return _Plan(kind="account", error_code="unknown_field")
    value = change.value if isinstance(change.value, dict) else None
    at = event_time(change.time)
    if value is None:
        return _Plan(kind=kind, error_code="unknown_shape")
    if at is None:
        return _Plan(kind=kind, error_code="no_event_time")
    event = _word(value.get("event"))
    if event is None:
        return _Plan(kind=kind, error_code="unknown_shape")

    if kind == "template":
        state = TEMPLATE_STATUS.get(event)
        name = _text(value.get("message_template_name"), 512)
        language = _text(value.get("message_template_language"), 32)
        if state is None:
            return _Plan(kind=kind, error_code="no_state")
        if name is None or language is None:
            return _Plan(kind=kind, error_code="unknown_shape")
        return _Plan(kind=kind, sql=_TEMPLATE_SQL, params={
            "state": state, "at": at, "name": name,
            "language": language_key(language)})

    digits = _digits_of(value.get(
        "display_phone_number" if kind == "quality" else "phone_number"))
    if kind == "quality":
        return _Plan(kind=kind, sql=_QUALITY_SQL, display_digits=digits,
                     params={"word": event, "at": at, "digits": digits})

    # account_update. A partner event names the account in `waba_info`. One
    # that names another account changes nothing here.
    # The webhook routed the change by `target_account_id`, so a partner
    # event reaches here under its `waba_info.waba_id`. Check it again: a
    # caller that routed by `entry.id` must not apply it.
    if "waba_info" in value and target_account_id(None, value) != waba_id:
        return _Plan(kind=kind, error_code="other_account")
    if event == "DISABLED_UPDATE":
        ban = value.get("ban_info")
        state = BAN_STATE.get(_word(ban.get("waba_ban_state")) or "") \
            if isinstance(ban, dict) else None
        if state is None:
            return _Plan(kind=kind, error_code="unknown_shape")
    else:
        state = ACCOUNT_STATE.get(event)
        if state is None:
            return _Plan(kind=kind, error_code="no_state")
    return _Plan(kind=kind, sql=_ACCOUNT_SQL, display_digits=digits,
                 params={"state": state, "at": at, "digits": digits},
                 lapse=state in LAPSE_STATES)


_ONE_NUMBER_SQL = f"""SELECT a.id FROM wa_accounts a
 WHERE {_TARGET} AND {_DIGITS}"""

_EVENT_STATE_SQL = """UPDATE wa_event SET state = 'ignored',
    error_code = :error_code, updated_at = now()
  WHERE id = :id"""


async def _one_number(db: Any, ids: list[str], digits: str | None) -> str | None:
    """The one number that a display number names, or None."""
    if digits is None:
        return None
    rows = (await db.execute(text(_ONE_NUMBER_SQL),
                             {"ids": ids, "digits": digits})).fetchall()
    return str(rows[0].id) if len(rows) == 1 else None


def is_lapse_change(waba_id: str, change: AccountChange) -> bool:
    """True when *change* says that the org lost the account. Pure."""
    return plan_account_change(waba_id, change).lapse


async def _apply_plan(db: Any, plan: _Plan, account_ids: list[str]) -> bool:
    """Run one plan. True when it changed a state or cleared a claim."""
    changed = int((await db.execute(
        text(plan.sql), {**plan.params, "ids": account_ids})).rowcount or 0) > 0
    if plan.lapse:
        cleared = await db.execute(text(_LAPSE_SQL), {
            "ids": account_ids, "at": plan.params["at"],
            "digits": plan.params.get("digits")})
        changed = int(cleared.rowcount or 0) > 0 or changed
    return changed


async def apply_account_events(
    db: Any, *, organization_id: str, waba_id: str, account_ids: list[str],
    changes: list[AccountChange],
) -> dict[str, int] | None:
    """Write the ledger rows of one account's changes, and apply each state.

    *db* is the webhook's one session, bound to *organization_id*, the one org
    that the resolver returned for *waba_id*. *account_ids* are the verified
    org rows that it returned. Returns the counts.

    An org that is not on ``WHATSAPP_BOTS_ORGS`` stays dark, with one
    exception (delta review A). A lapse change still clears the claim and
    sets its state, because clearing a claim only narrows access, and a
    lapse that a dark org drops is lost for good (Meta got its 200). It
    writes NO ledger row: the ledger stays empty for a dark org, and a
    repeat of the lapse changes nothing more. Every other change writes
    nothing. With no lapse, the result is None.
    """
    if not bots_enabled(organization_id):
        lapsed = 0
        for change in changes:
            plan = plan_account_change(waba_id, change)
            if plan.lapse:
                lapsed += await _apply_plan(db, plan, account_ids)
        _log.info("whatsapp.org_account.dark", changes=len(changes), lapsed=lapsed)
        return {"lapsed_dark": lapsed} if lapsed else None
    counts = {"applied": 0, "ignored": 0, "repeats": 0}
    for change in changes:
        plan = plan_account_change(waba_id, change)
        number = await _one_number(db, account_ids, plan.display_digits)
        row = (await db.execute(text(_EVENT_INSERT_SQL), {
            "account_id": number, "provider": PROVIDER,
            "event_id": account_event_id(waba_id, change), "kind": plan.kind,
            "state": "ignored" if plan.sql is None else "done",
            "error_code": plan.error_code,
        })).fetchone()
        if row is None:
            counts["repeats"] += 1
            continue
        if plan.sql is None:
            counts["ignored"] += 1
            continue
        if await _apply_plan(db, plan, account_ids):
            counts["applied"] += 1
        else:
            # A newer event set the state first, or no row matches.
            await db.execute(text(_EVENT_STATE_SQL),
                             {"id": row.id, "error_code": "stale_or_no_row"})
            counts["ignored"] += 1
    return counts


# ── The ledger writes of the hand-over consumer (WB-5b, §14.3) ─────────────
#
# `org_handover.py` calls these functions in its session, which is bound to
# one org. Each UPDATE is conditional on the state of the row, so two sweeps
# that read one row cannot both move it.

#: The ``error_code`` of a claimed row that waits for its one reply.
REPLY_DUE = "reply_due"
#: The ``error_code`` of a claimed row that a sweep found stale. Meta may
#: have the reply, so nothing sends again.
REPLY_UNSURE = "reply_unsure"
#: The ``error_code`` of a row whose transaction raised on each try.
CONSUMER_ERROR = "consumer_error"
#: The tries of a row whose transaction raises. Then the row ends ``failed``.
CONSUMER_MAX_TRIES = 3
#: A claimed row older than this, in minutes, is stale (§14.3).
STALE_REPLY_MINUTES = 15
#: The ``error_code`` of a row that rule 5a claimed for a workflow start
#: (WB-46a). The start runs after the commit of the claim.
FLOW_DUE = "flow_due"
#: The ``error_code`` of a row whose message started at least one run.
TO_FLOW = "to_flow"
#: The ``error_code`` of a row whose message started no run, so a person
#: holds the thread (the fallback of rule 5a).
FLOW_FALLBACK = "flow_fallback"
#: The ``error_code`` of a row that stayed ``running`` with ``flow_due``.
FLOW_STALE = "flow_stale"
#: The ``error_code`` of a ``received`` row that waits, because a workflow
#: run of its chat is busy (WB-46b-2, the lines a and b of rule 5a).
FLOW_BUSY = "flow_busy"
#: A row in ``running`` with ``flow_due`` older than this, in minutes, is
#: stale (§14.3 WB-46, "The path of rule 5a" step 6).
STALE_FLOW_MINUTES = 10
#: The codes that a ``running`` row holds. Each UPDATE that writes
#: ``running`` writes one of them.
_RUNNING_CODES = frozenset({REPLY_DUE, FLOW_DUE})
#: The states that :func:`move_message_event` may write.
_MOVE_STATES = frozenset({"running", "done", "ignored", "failed"})

_OPEN_MESSAGES_SQL = """SELECT id, account_id, event_id, received_at FROM wa_event
 WHERE kind = 'message' AND state = 'received' AND account_id IS NOT NULL
   AND error_code IS DISTINCT FROM 'flow_busy'
 ORDER BY received_at, id
 LIMIT :n"""

#: The held rows take turns: each hold writes ``updated_at``.
_HELD_MESSAGES_SQL = """SELECT id, account_id, event_id, received_at FROM wa_event
 WHERE kind = 'message' AND state = 'received' AND account_id IS NOT NULL
   AND error_code = 'flow_busy'
 ORDER BY updated_at, received_at, id
 LIMIT :n"""

_HOLD_SQL = """UPDATE wa_event SET error_code = 'flow_busy', updated_at = now()
 WHERE id = CAST(:id AS uuid) AND kind = 'message' AND state = 'received'
 RETURNING id"""

#: The rows of the chat that go before one row. ``older``: a row that came
#: first and still waits, held or not. ``claimed``: a row that a pass claimed
#: for a workflow. ``wa_event`` holds no chat id, so the read finds the chat by
#: the ``wamid`` after the first colon of the id.
_CHAT_AHEAD_SQL = """SELECT COALESCE(bool_or(e.state = 'received'), false) AS older,
       COALESCE(bool_or(e.state = 'running'), false) AS claimed
  FROM wa_event e JOIN wa_messages m
    ON m.account_id = e.account_id
   AND m.wa_message_id = substr(e.event_id, strpos(e.event_id, ':') + 1)
 WHERE e.account_id = CAST(:account AS uuid) AND e.kind = 'message'
   AND m.chat_id = CAST(:chat AS uuid) AND e.id <> CAST(:id AS uuid)
   AND ((e.state = 'running' AND e.error_code = 'flow_due')
        OR (e.state = 'received' AND (e.received_at, e.id) < (
            SELECT o.received_at, o.id FROM wa_event o
             WHERE o.id = CAST(:id AS uuid))))"""

_MOVE_SQL = """UPDATE wa_event SET state = :state, error_code = :code, updated_at = now()
 WHERE id = CAST(:id AS uuid) AND kind = 'message' AND state = 'received'
 RETURNING id"""

_FINISH_SQL = """UPDATE wa_event SET state = :state, error_code = :code, updated_at = now()
 WHERE id = CAST(:id AS uuid) AND kind = 'message' AND state = 'running'
   AND error_code = 'reply_due'
 RETURNING id"""

_STALE_SQL = """UPDATE wa_event SET state = 'failed', error_code = 'reply_unsure',
       updated_at = now()
 WHERE kind = 'message' AND state = 'running' AND error_code = 'reply_due'
   AND updated_at < now() - make_interval(mins => CAST(:mins AS integer))
 RETURNING id"""

_STALE_FLOW_SQL = """UPDATE wa_event SET state = 'failed', error_code = 'flow_stale',
       updated_at = now()
 WHERE kind = 'message' AND state = 'running' AND error_code = 'flow_due'
   AND updated_at < now() - make_interval(mins => CAST(:mins AS integer))
 RETURNING id"""

#: The flow starts of one number in 24 hours (the cap of rule 5a). It also
#: counts a row that waits for its start, so two passes under the capture
#: lock cannot both pass the cap.
_FLOW_STARTS_SQL = """SELECT count(*) FROM wa_event
 WHERE account_id = CAST(:account AS uuid) AND kind = 'message'
   AND ((state = 'done' AND error_code = 'to_flow')
        OR (state = 'running' AND error_code = 'flow_due'))
   AND updated_at > now() - interval '24 hours'"""

_FLOW_CLAIM_SQL = """UPDATE wa_event SET updated_at = now()
 WHERE id = CAST(:id AS uuid) AND kind = 'message' AND state = 'running'
   AND error_code = 'flow_due'
 RETURNING id"""

_FLOW_END_SQL = """UPDATE wa_event SET state = :state, error_code = :code, updated_at = now()
 WHERE id = CAST(:id AS uuid) AND kind = 'message' AND state = 'running'
   AND error_code = 'flow_due'
 RETURNING id"""

# `tries` on the right side is the value before the UPDATE.
_TRY_SQL = """UPDATE wa_event SET tries = tries + 1,
       state = CASE WHEN tries + 1 >= :max THEN 'failed' ELSE state END,
       error_code = CASE WHEN tries + 1 >= :max THEN 'consumer_error'
                         ELSE error_code END,
       updated_at = now()
 WHERE id = CAST(:id AS uuid) AND kind = 'message' AND state = 'received'
 RETURNING state"""


async def open_message_events(db: Any, limit: int) -> list[Any]:
    """The oldest ``received`` message rows of the bound org that do not wait
    for their chat, at most *limit*. Each row has ``id``, ``account_id``, ``event_id`` and
    ``received_at``."""
    return list((await db.execute(text(_OPEN_MESSAGES_SQL), {"n": int(limit)})).fetchall())


async def held_message_events(db: Any, limit: int) -> list[Any]:
    """The held rows of the bound org (:data:`FLOW_BUSY`), at most *limit*,
    in the shape of :func:`open_message_events`. The row that waited longest
    since its last look comes first, so no chat blocks another one."""
    return list((await db.execute(text(_HELD_MESSAGES_SQL), {"n": int(limit)})).fetchall())


async def chat_ahead(
    db: Any, account_id: Any, chat_id: str, event_pk: str,
) -> tuple[bool, bool]:
    """``(older, claimed)`` of the rows of *chat_id* that go before *event_pk*
    (the lines a and b of rule 5a). The caller holds the lock of the chat row,
    so no new claim can appear while it reads."""
    row = (await db.execute(text(_CHAT_AHEAD_SQL), {
        "account": str(account_id), "chat": str(chat_id), "id": str(event_pk)})).fetchone()
    return bool(row.older), bool(row.claimed)


async def hold_message_event(db: Any, event_pk: str) -> bool:
    """Keep one row ``received`` with :data:`FLOW_BUSY`, for a later pass. It
    adds nothing to ``tries``. False when another sweep moved the row."""
    row = (await db.execute(text(_HOLD_SQL), {"id": str(event_pk)})).fetchone()
    return row is not None


async def move_message_event(db: Any, event_pk: str, state: str, code: str | None) -> bool:
    """Move one message row from ``received`` to *state* with *code*. True
    when this call moved it. False when another sweep moved it first.

    ``running`` is the claim of a reply or of a workflow start, so it takes
    only :data:`REPLY_DUE` or :data:`FLOW_DUE` (WB-46a)."""
    if state not in _MOVE_STATES:
        raise ValueError(f"not a state of the consumer: {state!r}")
    if (state == "running") != (code in _RUNNING_CODES):
        raise ValueError("only a claim writes running, with reply_due or flow_due")
    row = (await db.execute(text(_MOVE_SQL), {
        "id": str(event_pk), "state": state, "code": code})).fetchone()
    return row is not None


async def finish_reply(db: Any, event_pk: str, state: str, code: str | None) -> bool:
    """End one claimed row after its send: ``done`` or ``failed``. It
    matches only ``running`` with :data:`REPLY_DUE`, so a row that the stale
    rule ended stays as it is."""
    if state not in ("done", "failed"):
        raise ValueError(f"a reply ends done or failed, not {state!r}")
    row = (await db.execute(text(_FINISH_SQL), {
        "id": str(event_pk), "state": state, "code": code})).fetchone()
    return row is not None


async def end_stale_replies(db: Any, minutes: int = STALE_REPLY_MINUTES,
                            flow_minutes: int = STALE_FLOW_MINUTES) -> int:
    """End each claimed row of the bound org older than *minutes* as
    ``failed`` with :data:`REPLY_UNSURE`. Returns the count. Nothing sends.

    WB-46a: it also ends each row in ``running`` with :data:`FLOW_DUE` older
    than *flow_minutes* as ``failed`` with :data:`FLOW_STALE`. It starts no
    run and makes no task. The count holds both kinds."""
    replies = len((await db.execute(text(_STALE_SQL), {"mins": int(minutes)})).fetchall())
    flows = len((await db.execute(text(_STALE_FLOW_SQL),
                                  {"mins": int(flow_minutes)})).fetchall())
    return replies + flows


async def flow_starts(db: Any, account_id: Any) -> int:
    """The flow starts of the number *account_id* in the last 24 hours: the
    rows that ended ``done`` with :data:`TO_FLOW`, and the rows that wait in
    ``running`` with :data:`FLOW_DUE`. The caller holds
    :func:`lock_capture` of the number (WB-46a, the cap)."""
    return int((await db.execute(text(_FLOW_STARTS_SQL), {
        "account": str(account_id)})).scalar() or 0)


async def claim_flow_fallback(db: Any, event_pk: str) -> bool:
    """The first write of the fallback of rule 5a. It matches only
    ``running`` with :data:`FLOW_DUE`, and it locks the row until the
    transaction ends. False: the stale end or another pass took the row,
    and the caller writes nothing more."""
    row = (await db.execute(text(_FLOW_CLAIM_SQL), {"id": str(event_pk)})).fetchone()
    return row is not None


async def end_flow(db: Any, event_pk: str, state: str, code: str | None) -> bool:
    """End one row in ``running`` with :data:`FLOW_DUE`: ``done`` with
    :data:`TO_FLOW` after a start, or an end of the fallback (``done`` or
    ``ignored``). True when this call moved it."""
    if state not in ("done", "ignored"):
        raise ValueError(f"a flow row ends done or ignored, not {state!r}")
    row = (await db.execute(text(_FLOW_END_SQL), {
        "id": str(event_pk), "state": state, "code": code})).fetchone()
    return row is not None


async def note_consumer_error(
    db: Any, event_pk: str, max_tries: int = CONSUMER_MAX_TRIES,
) -> str | None:
    """Add 1 to ``tries`` of a ``received`` message row whose transaction
    raised. On try *max_tries* the row ends ``failed`` with
    :data:`CONSUMER_ERROR`. Returns the state after the UPDATE, or None when
    the row is no longer ``received``."""
    row = (await db.execute(text(_TRY_SQL), {
        "id": str(event_pk), "max": int(max_tries)})).fetchone()
    return None if row is None else str(row.state)


# ── Retention ───────────────────────────────────────────────────────────────

_PRUNE_SQL = """DELETE FROM wa_event WHERE id IN (
    SELECT id FROM wa_event
     WHERE received_at < now() - make_interval(days => CAST(:days AS integer))
     ORDER BY received_at
     LIMIT :n)"""


async def prune_org(organization_id: str) -> int:
    """Delete the old ledger rows of ONE org, bound. Returns the count."""
    async with tenant_session(organization_id) as db:
        result = await db.execute(text(_PRUNE_SQL), {
            "days": RETENTION_DAYS, "n": PRUNE_BATCH,
        })
    return int(result.rowcount or 0)


async def _organization_ids() -> list[str]:
    """Every organization id, from the RLS-EXEMPT ``organization`` table.

    The one unbound read of the sweep (a tenant-discovery site). It lists
    every org, not only the orgs of the flag, so a row outlives neither a
    ``*`` value nor an org that left the list.
    """
    # H4: tenant discovery for a background loop. The org is the answer, and
    # each delete after it binds one org with `tenant_session`.
    db = await get_db()
    try:
        rows = (await db.execute(text("SELECT id FROM organization ORDER BY id"))).fetchall()
    finally:
        await db.close()
    return [str(r.id) for r in rows]


async def prune_org_fully(organization_id: str) -> int:
    """Delete the old rows of ONE org, a batch at a time, until a batch
    deletes fewer rows than :data:`PRUNE_BATCH`. At most
    :data:`PRUNE_MAX_BATCHES` batches, and each batch is its own short
    transaction. A cancel stops it between two batches."""
    deleted = 0
    for _ in range(PRUNE_MAX_BATCHES):
        n = await prune_org(organization_id)
        deleted += n
        if n < PRUNE_BATCH:
            break
        await asyncio.sleep(0)
    return deleted


async def sweep_once() -> int:
    """One pass: bind each org in turn and delete its old rows. Needs no
    SECURITY DEFINER function. One bad org does not stop the others."""
    deleted = 0
    for org in await _organization_ids():
        try:
            deleted += await prune_org_fully(org)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("whatsapp.org_events.prune_failed",
                         organization_id=org, error_type=type(exc).__name__)
    if deleted:
        _log.info("whatsapp.org_events.pruned", rows=deleted)
    return deleted


async def bot_organization_ids() -> list[str]:
    """The orgs that ``WHATSAPP_BOTS_ORGS`` holds, for the hand-over
    consumer (WB-5b). With the flag empty it reads nothing and returns ``[]``.
    Else it reads the one unbound org list of :func:`_organization_ids` and
    keeps the orgs of :func:`bots_enabled`."""
    if not bots_on_for_any_org():
        return []
    return [org for org in await _organization_ids() if bots_enabled(org)]


_sweep_task: asyncio.Task[None] | None = None


async def _sweep_loop() -> None:
    while True:
        try:
            await sweep_once()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one bad pass never ends the loop
            _log.warning("whatsapp.org_events.sweep_failed",
                         error_type=type(exc).__name__)
        await asyncio.sleep(SWEEP_EVERY_S)


async def start_sweep() -> None:
    """Start the one retention loop (the gateway lifespan)."""
    global _sweep_task
    if _sweep_task and not _sweep_task.done():
        return
    _sweep_task = asyncio.create_task(_sweep_loop())
    _log.info("whatsapp.org_events.sweep_started")


async def stop_sweep() -> None:
    """Cancel the retention loop and wait for it to end (gateway shutdown)."""
    global _sweep_task
    task, _sweep_task = _sweep_task, None
    if task and not task.done():
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
