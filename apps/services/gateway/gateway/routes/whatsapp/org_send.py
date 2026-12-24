"""WS-WB WB-1c — the one send function of an org number.

Spec: ``project-docs/specs/whatsapp_bots.md`` §5, §10.2, §10.3 and §14.3
(WB-1c). Task 4635.

Each send from an org number passes :func:`send_from_org_number`. It is a
function, never a route and never an agent tool. ``tests/unit/
test_wa_send_function.py`` holds the list of the modules that may import it.
WB-5 (the fixed reply) and O9 (sends to outside people) add theirs.

The rules here:

* **The org comes from the bound tenant and the row.** The caller is server
  code with a tenant bound from its authenticated session or its job record
  (``bind_tenant``), never from request input. The function reads the chat
  and its account in its OWN short ``tenant_session()``, under RLS.
* **No connection across the Meta call.** The read session closes before the
  call, and the write opens a new one after it. So the function never holds
  a connection while it waits on Meta, and it never needs a second one while
  it holds one. The caller calls it with NO open transaction of its own.
* **Refuse before the driver.** The input checks, the dead rule, the group
  rule, the window and the template state run first. Each refusal calls no
  driver and writes no row. A bad input reads nothing.
* **The early status.** The write takes the outbound lock of its account
  (``org_events.lock_outbound``), writes the row and applies each status
  that came first (``org_events.apply_early_statuses``).
* **Never send twice.** A failure of the driver gives a code from the one
  classification (``whatsapp_ingestion.providers.failure``), and nothing
  tries again. When Meta accepted and the write failed, the result says
  ``sent`` with ``recorded`` False. A cancel during the write does not stop
  the write (``asyncio.shield``), and a line logs it.
* **No link card.** A bot text goes with ``preview_url`` False (§14.3).
* **What a log line holds.** The account id, the chat id, a reason code and
  an error class. Never the text, a phone number, a ``wamid`` or a token.
  A ``wamid`` holds the phone number in a code, and the error of the driver
  can name the person.
"""

from __future__ import annotations

import asyncio
import dataclasses
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from gateway.db import current_tenant, tenant_session
from gateway.routes.whatsapp import org_events, reauth
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_send")

# ── The reason codes ────────────────────────────────────────────────────────

NOT_FOUND = "not_found"
NO_TENANT = "no_tenant"
NOT_ORG_NUMBER = "not_org_number"
DARK = "dark"
NUMBER_DEAD = "number_dead"
NUMBER_RESTRICTED = "number_restricted"
NUMBER_UNCLAIMED = "number_unclaimed"
#: Meta refused the stored token of the number (WS-20 WA-C4a, ``reauth.py``).
#: An admin connects the number again. Dark behind ``WHATSAPP_REAUTH_ORGS``.
NUMBER_REAUTH = "number_reauth"
NO_GROUPS_CAPABILITY = "no_groups_capability"
WINDOW_CLOSED = "window_closed"
TEMPLATE_NOT_APPROVED = "template_not_approved"
BAD_REQUEST = "bad_request"
DRIVER_UNSUPPORTED = "driver_unsupported"
DRIVER_UNAVAILABLE = "driver_unavailable"
RECORD_FAILED = "record_failed"
#: A database fault in the read: the database is down, the pool is full or
#: the bound tenant is bad. The function then calls no driver.
READ_FAILED = "read_failed"
# The driver failures come from `whatsapp_ingestion.providers.failure`:
# `send_retry`, `send_refused` and `send_unsure`.

#: The states of a dead number (§14.3). Not `LAPSE_STATES`: a lapse is the
#: loss of the claim, and a dead number is a wider set.
DEAD_STATES = frozenset({"disabled", "deleted", "offboarded", "disconnected"})
#: The states that send. NULL means that no event came since the connect.
LIVE_STATES = frozenset({None, "active", "scheduled_for_disable"})
#: The owner chose strict on 2026-12-01 (Q-WB-3): this state refuses each send.
RESTRICTED_STATE = "restricted"

#: The longest text of one Cloud API text message.
MAX_TEXT = 4096
_MAX_ID = 512
_MAX_TEMPLATE_NAME = 512
_MAX_LANGUAGE = 32
#: A chat id in its one canonical form. `uuid.UUID` also takes `urn:uuid:`,
#: braces and no dashes, and Postgres refuses some of those forms.
_CANONICAL_UUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

#: The longest wait of the write on a lock. After it the write fails, and
#: the result says `record_failed`. It never hangs. A webhook batch of 15000
#: statuses holds the outbound lock of its account for about 6.5 seconds, so
#: 10 seconds left too small a margin. The large-batch test of
#: `test_wa_send_function_r8.py` holds a send behind such a batch.
WRITE_LOCK_TIMEOUT = "30s"
_LOCK_TIMEOUT_SQL = "SELECT set_config('lock_timeout', :t, true)"

#: The writes that go on after a cancel of their caller, with the ids of
#: each one for its log line. :func:`drain_pending_writes` awaits them at
#: shutdown, and a test awaits them too.
_PENDING_WRITES: dict[asyncio.Task[Any], dict[str, str]] = {}
#: The longest wait of the shutdown drain for the writes to end, in seconds.
#: A write takes some milliseconds. A longer wait waits only on a stalled
#: database link, and the restart gap must stay inside the 25 s retry of the
#: workbench (``test_gateway_drain.py``).
DRAIN_TIMEOUT_S = 1.5
#: The longest wait for the cancel of a late write to end, in seconds. A
#: cancel on a stalled link can wait for ever on its rollback, so this wait
#: has a bound too. Then the drain returns.
DRAIN_GRACE_S = 0.5


@dataclasses.dataclass(frozen=True)
class OrgTemplate:
    """A template to send: the name and the language as the caller names them.
    The send uses the language as the approved row stores it."""
    name: str
    language: str
    components: list[dict[str, Any]] | None = None


@dataclasses.dataclass(frozen=True)
class OrgSendResult:
    """What one call did. *sent* is True when Meta accepted the message.
    *recorded* is True when its ``wa_messages`` row committed. *reason* is a
    code for each result that is not a clean send."""
    sent: bool
    reason: str | None = None
    wa_message_id: str | None = None
    send_regime: str | None = None
    recorded: bool = False


def _refused(reason: str) -> OrgSendResult:
    return OrgSendResult(sent=False, reason=reason)


# ── The checks (pure) ───────────────────────────────────────────────────────


def number_refusal(row: Any) -> str | None:
    """Why this number may not send, or None. Pure, and in this order: the
    owner, the flag, the state, the claim (§14.3 WB-1c), then the sign-in
    (WS-20 WA-C4a)."""
    if getattr(row, "owner_kind", None) != "org":
        return NOT_ORG_NUMBER
    if not org_events.bots_enabled(str(row.organization_id)):
        return DARK
    state = row.account_state
    if state in DEAD_STATES:
        return NUMBER_DEAD
    if state == RESTRICTED_STATE:
        return NUMBER_RESTRICTED
    if state not in LIVE_STATES:
        # A word that this module does not know fails closed.
        return NUMBER_DEAD
    if row.waba_verified_at is None:
        return NUMBER_UNCLAIMED
    if reauth.is_held(row):
        return NUMBER_REAUTH
    return None


def _clean(value: Any, limit: int, *, controls: bool) -> bool:
    """True for a str that Postgres and Meta take: not blank, not longer than
    *limit*, no NUL, no lone surrogate. *controls* False also refuses every
    other control character. Pure."""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        return False
    if "\x00" in value:
        return False
    if not controls and any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def request_refusal(
    text_body: Any, template: Any, reply_to: Any = None,
) -> str | None:
    """Why the request itself is wrong, or None. Pure. One of a text or a
    template, never both and never neither. Each value is one that Postgres
    and Meta take (F5)."""
    if (text_body is None) == (template is None):
        return BAD_REQUEST
    if reply_to is not None and not _clean(reply_to, _MAX_ID, controls=False):
        return BAD_REQUEST
    if text_body is not None:
        return None if _clean(text_body, MAX_TEXT, controls=True) else BAD_REQUEST
    if not isinstance(template, OrgTemplate):
        return BAD_REQUEST
    if not _clean(template.name, _MAX_TEMPLATE_NAME, controls=False):
        return BAD_REQUEST
    if not _clean(template.language, _MAX_LANGUAGE, controls=False):
        return BAD_REQUEST
    return None


def is_chat_id(value: Any) -> bool:
    """True only for a UUID in its canonical 36-character form. Pure."""
    return isinstance(value, str) and bool(_CANONICAL_UUID.fullmatch(value))


# ── The read (its own short session) ────────────────────────────────────────

_CHAT_SQL = """SELECT c.id, c.account_id, c.wa_chat_id, c.kind AS chat_kind,
       c.service_window_expires_at,
       a.organization_id, a.owner_kind, a.account_state, a.waba_verified_at,
       a.phone_number_id, a.provider, a.sync_status
  FROM wa_chats c
  JOIN wa_accounts a ON a.id = c.account_id
 WHERE c.id = CAST(:chat_id AS uuid)"""

_TEMPLATE_SQL = """SELECT t.language FROM wa_templates t
 WHERE t.account_id = :account_id AND t.name = :name
   AND lower(replace(btrim(t.language), '-', '_')) = :language
   AND t.meta_status = 'approved'
 ORDER BY t.language
 LIMIT 1"""


@dataclasses.dataclass
class _Plan:
    row: Any = None
    refusal: str | None = None
    language: str | None = None
    provider: Any = None


async def _check(
    db: Any, row: Any, template: OrgTemplate | None,
) -> tuple[str | None, str | None]:
    """``(refusal, language)`` for one read chat. The steps 2 and 3 of §14.3:
    the dead rule, the driver, the group, then the window or the template.
    *language* is the form that the approved row stores."""
    from gateway.routes.whatsapp.transport.send import window_is_open
    from whatsapp_ingestion.providers.factory import capabilities_of

    refusal = number_refusal(row)
    if refusal is not None:
        return refusal, None
    if row.provider != "cloud_api":
        # WB-1a decision 5: an org row is a Cloud API row. Fail closed.
        return DRIVER_UNSUPPORTED, None
    capabilities = capabilities_of(row.provider)
    if row.chat_kind == "group" and "groups" not in capabilities:
        return NO_GROUPS_CAPABILITY, None
    if template is None:
        if not window_is_open(row.service_window_expires_at):
            return WINDOW_CLOSED, None
        return None, None
    if "templates" not in capabilities:
        return DRIVER_UNSUPPORTED, None
    hit = (await db.execute(text(_TEMPLATE_SQL), {
        "account_id": str(row.account_id), "name": template.name,
        "language": org_events.language_key(template.language),
    })).fetchone()
    if hit is None:
        return TEMPLATE_NOT_APPROVED, None
    return None, str(hit.language)


async def _read(chat_id: str, template: OrgTemplate | None) -> _Plan:
    """Read, check and build the driver in ONE short session of the bound
    tenant. The session closes before the caller reaches Meta."""
    try:
        return await _read_in_session(chat_id, template)
    except Exception as exc:
        # A database fault: the database is down, the pool is full, or the
        # bound tenant is not one that the policy takes. The function raises
        # only a cancel, so the fault becomes a code. No driver was called.
        _log.warning("whatsapp.org_send.read_failed", chat_id=chat_id,
                     error_class=type(exc).__name__)
        return _Plan(refusal=READ_FAILED)


async def _read_in_session(chat_id: str, template: OrgTemplate | None) -> _Plan:
    from gateway.routes.whatsapp import core

    async with tenant_session() as db:
        row = (await db.execute(text(_CHAT_SQL), {"chat_id": chat_id})).fetchone()
        if row is None:
            return _Plan(refusal=NOT_FOUND)
        refusal, language = await _check(db, row, template)
        if refusal is not None:
            return _Plan(row=row, refusal=refusal)
        try:
            provider, _store, _acc = await core._provider_for_account(
                db, str(row.account_id))
        except reauth.NumberNeedsReauth:  # marked after the read of the chat
            return _Plan(row=row, refusal=NUMBER_REAUTH)
        except Exception as exc:  # the 404 of core, a decrypt or a credential error
            _log.warning("whatsapp.org_send.driver_unavailable",
                         account_id=str(row.account_id), chat_id=str(row.id),
                         error_class=type(exc).__name__)
            return _Plan(row=row, refusal=DRIVER_UNAVAILABLE)
        return _Plan(row=row, language=language, provider=provider)


# ── The write (a new short session of the same org) ─────────────────────────

_INSERT_SQL = """INSERT INTO wa_messages
    (id, account_id, chat_id, wa_message_id, direction, sender, kind,
     body_text, quoted_wa_message_id, send_regime, template_name, sent_at)
  VALUES
    (:id, :account_id, :chat_id, :wamid, 'out', '{}'::jsonb, 'text',
     :body, :reply_to, :regime, :template, :sent_at)
  ON CONFLICT (account_id, wa_message_id) DO NOTHING"""

# SKIP LOCKED: another transaction that holds the chat row never makes the
# write wait on it.
_CHAT_TOUCH_SQL = """UPDATE wa_chats SET last_message_at = :now, updated_at = now()
 WHERE id = (SELECT id FROM wa_chats WHERE id = :chat_id
             FOR NO KEY UPDATE SKIP LOCKED)"""


async def _record(
    *, organization_id: str, account_id: str, chat_id: str,
    phone_number_id: str, wamid: str, body: str, reply_to: str | None,
    regime: str, template_name: str | None,
) -> int:
    """Write the outbound row and apply the early statuses, in ONE new
    transaction of the org of the row. Returns the count of early statuses.

    The order inside it is the order of §14.3: the lock, the row, the early
    statuses, then the chat. The lock ends with the commit, so a status
    that waits on it sees the committed row.
    """
    now = datetime.now(UTC)
    async with tenant_session(organization_id) as db:
        await db.execute(text(_LOCK_TIMEOUT_SQL), {"t": WRITE_LOCK_TIMEOUT})
        await org_events.lock_outbound(db, account_id)
        await db.execute(text(_INSERT_SQL), {
            "id": str(uuid.uuid4()), "account_id": account_id,
            "chat_id": chat_id, "wamid": wamid, "body": body,
            "reply_to": reply_to, "regime": regime,
            "template": template_name, "sent_at": now,
        })
        early = await org_events.apply_early_statuses(
            db, account_id=account_id, phone_number_id=phone_number_id,
            wamid=wamid)
        await db.execute(text(_CHAT_TOUCH_SQL), {"now": now, "chat_id": chat_id})
    return early


async def _record_logged(**kwargs: Any) -> int | None:
    """:func:`_record`, with its own log line. None when it failed. It logs
    by itself, so a write that outlives a cancelled caller still leaves a
    line (F4)."""
    ids = {"account_id": kwargs["account_id"], "chat_id": kwargs["chat_id"]}
    try:
        early = await _record(**kwargs)
    except Exception as exc:
        # Meta has the message, and no row records it. Never send again.
        _log.error("whatsapp.org_send.record_failed", regime=kwargs["regime"],
                   error_class=type(exc).__name__, **ids)
        return None
    _log.info("whatsapp.org_send.sent", regime=kwargs["regime"],
              early_statuses=early, **ids)
    return early


def _forget_write(task: asyncio.Task[Any]) -> None:
    _PENDING_WRITES.pop(task, None)


async def drain_pending_writes(
    timeout: float = DRAIN_TIMEOUT_S, grace: float = DRAIN_GRACE_S,
) -> int:
    """Wait for each write that outlived a cancel of its caller. Returns the
    count with no known commit.

    The gateway calls this at shutdown, before the audit drain (``main.py``).
    So the line ``record_continues`` of a cancelled caller is true: the write
    ends, and it logs its own ``sent`` or ``record_failed``.

    A write that does not end inside *timeout* is cancelled. The drain then
    waits *grace* at most for each cancel to end. A cancel on a stalled link
    can wait for ever on its rollback, so this wait has a bound too. Each late
    write that did not end with its own log line gets a line ``record_failed``
    with ``drain_timeout``, also when its cancel did not end. The drain never
    says ``sent`` for it, and it never raises.

    A write whose cancel did not end stays behind as a task. The final cancel
    of ``asyncio.run`` cancels it again at loop shutdown, and a second cancel
    ends a rollback that waits on a stalled link. A task that ignores each
    cancel holds the loop until systemd kills the process (``TimeoutStopSec``).
    The old unbounded drain held the lifespan in that case, before the audit
    drain, so the bound only moves such a wait to after the audit drain.
    """
    pending = {t: ids for t, ids in list(_PENDING_WRITES.items()) if not t.done()}
    if not pending:
        return 0
    _done, still = await asyncio.wait(set(pending), timeout=max(0.0, timeout))
    late = list(still)
    if not late:
        return 0
    for task in late:
        task.cancel()
    await asyncio.wait(late, timeout=max(0.0, grace))
    unknown = 0
    for task in late:
        if task.done() and not task.cancelled() and task.exception() is None:
            continue  # it ended and logged its own `sent` or `record_failed`
        unknown += 1
        ids = pending[task]
        _log.error("whatsapp.org_send.record_failed", reason="drain_timeout",
                   regime=ids.get("regime"),
                   error_class="CancelledError" if task.done() else "cancel_not_done",
                   account_id=ids.get("account_id"), chat_id=ids.get("chat_id"))
    return unknown


# ── The one function ────────────────────────────────────────────────────────


async def send_from_org_number(
    *, chat_id: str, text: str | None = None,
    template: OrgTemplate | None = None, reply_to: str | None = None,
) -> OrgSendResult:
    """Send one message on an org number, or refuse with a reason code.

    The caller is server code. It binds its tenant from its own session or
    job record (``bind_tenant``), and it calls this with no open transaction
    of its own. The function opens one short session to read and one to
    write, and it holds none while Meta answers. A chat of another org reads
    as ``not_found``. A database fault in the read gives ``read_failed``. It
    never raises, except ``CancelledError``. §14.3 WB-1c lists the steps and
    the codes.
    """
    from whatsapp_ingestion.providers.failure import SEND_UNSURE, send_failure

    text_body = text
    bad = request_refusal(text_body, template, reply_to)
    if bad is not None:
        return _refused(bad)
    if not is_chat_id(chat_id):
        # Another form would read nothing, or fail the cast in Postgres.
        return _refused(NOT_FOUND)
    if not current_tenant():
        return _refused(NO_TENANT)

    plan = await _read(chat_id, template)
    if plan.refusal is not None:
        if plan.row is not None:
            _log.info("whatsapp.org_send.refused", account_id=str(plan.row.account_id),
                      chat_id=str(plan.row.id), reason=plan.refusal)
        return _refused(plan.refusal)
    row = plan.row
    ids = {"account_id": str(row.account_id), "chat_id": str(row.id)}
    regime = "template" if template is not None else "session"

    try:
        if regime == "template":
            wamid = await plan.provider.send_template(
                row.wa_chat_id, template.name, plan.language or template.language,
                components=template.components)
        else:
            wamid = await plan.provider.send_text(
                row.wa_chat_id, text_body, reply_to_wa_message_id=reply_to,
                preview_url=False)
    except asyncio.CancelledError:
        # Meta may have the message, and no id came back to record it.
        _log.warning("whatsapp.org_send.cancelled", reason=SEND_UNSURE, **ids)
        raise
    except Exception as exc:
        reason = send_failure(exc)
        # No session is open here. A stale outcome keeps `send_refused`: the
        # number has a new token, and this one message did not go out.
        if await reauth.note_refusal(exc, plan.provider) in (
                reauth.MARKED, reauth.MARK_FAILED):
            reason = NUMBER_REAUTH
        # The class only. The error of the driver can hold Meta's answer,
        # and that answer can name the person.
        _log.warning("whatsapp.org_send.failed", reason=reason,
                     error_class=type(exc).__name__, **ids)
        return _refused(reason)
    if not isinstance(wamid, str) or not wamid.strip():
        # Meta answered, and the answer had no id. It may have the message.
        _log.warning("whatsapp.org_send.failed", reason=SEND_UNSURE,
                     error_class="no_wamid", **ids)
        return _refused(SEND_UNSURE)

    write = asyncio.ensure_future(_record_logged(
        organization_id=str(row.organization_id), account_id=ids["account_id"],
        chat_id=ids["chat_id"], phone_number_id=str(row.phone_number_id),
        wamid=wamid,
        body=text_body if regime == "session" else f"[template: {template.name}]",
        reply_to=reply_to if regime == "session" else None, regime=regime,
        template_name=template.name if regime == "template" else None))
    _PENDING_WRITES[write] = dict(ids, regime=regime)
    write.add_done_callback(_forget_write)
    try:
        early = await asyncio.shield(write)
    except asyncio.CancelledError:
        # The write goes on, and it logs its own end. The caller must not
        # send again: Meta has the message.
        _log.warning("whatsapp.org_send.cancelled_after_send",
                     reason="record_continues", **ids)
        raise
    if early is None:
        return OrgSendResult(sent=True, reason=RECORD_FAILED, wa_message_id=wamid,
                             send_regime=regime, recorded=False)
    return OrgSendResult(sent=True, wa_message_id=wamid, send_regime=regime,
                         recorded=True)
