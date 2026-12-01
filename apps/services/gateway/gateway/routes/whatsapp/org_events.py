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
* **A message** row stays ``received``. No consumer ships in WB-1a, and WB-5
  takes it. **A status** and **an echo** apply at once, so they end ``done``.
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

The ledger holds no message text, and no log line here holds one.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
from typing import Any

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


def bots_enabled(organization_id: str | None) -> bool:
    """True when ``WHATSAPP_BOTS_ORGS`` holds *organization_id*, or ``*``.

    The one reader of the flag. It reads the settings on each call, so a
    SIGHUP reload applies a change. Empty, the default, is off for each org.
    """
    if not organization_id:
        return False
    orgs = _parse_orgs(str(get_settings().whatsapp_bots_orgs or ""))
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
    from whatsapp_ingestion.providers.webhook import normalize_delivery_status

    history = sum(1 for m in result.messages if m.from_history)
    if not bots_enabled(organization_id):
        _log.info("whatsapp.org_number.dark", account_id=account_id,
                  messages=len(result.messages), statuses=len(result.statuses))
        return None

    counts = {"messages": 0, "echoes": 0, "statuses": 0, "repeats": 0,
              "ignored": 0}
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

    statuses: list[Any] = []
    for status in result.statuses:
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
        if await _record(db, account_id, event_id, "status", "done"):
            statuses.append(status)
            counts["statuses"] += 1
        else:
            counts["repeats"] += 1

    # The one persist path. A status moves forward only there. The batch
    # holds no history, no address-book change and no import progress.
    await persist_sync_result(db, account_id, SyncResult(
        messages=messages, statuses=statuses, contacts=list(result.contacts),
        phone_number_id=phone_number_id))

    if history or result.contact_changes or result.history_progress:
        _log.info("whatsapp.org_number.coexistence_skipped",
                  account_id=account_id, history_messages=history,
                  contact_changes=len(result.contact_changes),
                  history_progress=len(result.history_progress))
    return counts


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


async def sweep_once() -> int:
    """One pass: bind each org in turn and delete its old rows. Needs no
    SECURITY DEFINER function. One bad org does not stop the others."""
    deleted = 0
    for org in await _organization_ids():
        try:
            deleted += await prune_org(org)
        except Exception as exc:
            _log.warning("whatsapp.org_events.prune_failed",
                         organization_id=org, error_type=type(exc).__name__)
    if deleted:
        _log.info("whatsapp.org_events.pruned", rows=deleted)
    return deleted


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
    """Cancel the retention loop (gateway shutdown)."""
    global _sweep_task
    task, _sweep_task = _sweep_task, None
    if task and not task.done():
        task.cancel()
