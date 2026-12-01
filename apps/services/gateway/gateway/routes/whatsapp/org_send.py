"""WS-WB WB-1c — the one send function of an org number.

Spec: ``project-docs/specs/whatsapp_bots.md`` §5, §10.2, §10.3 and §14.3
(WB-1c). Task 4635.

Each send from an org number passes :func:`send_from_org_number`. It is a
function, never a route and never an agent tool. ``tests/unit/
test_wa_send_function.py`` holds the list of the modules that may import it.
WB-5 (the fixed reply) and O9 (sends to outside people) add theirs.

The rules here:

* **The org comes from the row.** The chat and its account are read on the
  caller's org-bound session, under RLS. No parameter names an org.
* **Refuse before the driver.** The dead rule, the group rule, the window and
  the template state run first. Each refusal builds no driver, calls no
  driver and writes no row.
* **No lock across the Meta call.** The function takes no row lock and no
  advisory lock before the call. The write runs in a new short transaction
  of the same org after Meta answers. So a slow answer holds no lock that
  the webhook needs, and a rollback of the caller keeps the record of a
  message that Meta has.
* **The early status.** The write takes the outbound lock of its ``wamid``
  (``org_events.lock_outbound``), writes the row and applies each status
  that came first (``org_events.apply_early_statuses``).
* **Never send twice.** A failure of the driver gives a reason code from
  ``reach/whatsapp.send_failure``, and nothing tries again here. When Meta
  accepted and the write failed, the result says ``sent`` with ``recorded``
  False. A second send would reach the person twice.
* **No link card.** A bot text goes with ``preview_url`` False (§14.3).
* **What a log line holds.** The account id, the chat id, a reason code and
  an error class. Never the text, a phone number, a ``wamid`` or a token.
  A ``wamid`` holds the phone number in a code, and the error of the driver
  can name the person.
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from gateway.db import tenant_session
from gateway.routes.whatsapp import org_events
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_send")

# ── The reason codes ────────────────────────────────────────────────────────

NOT_FOUND = "not_found"
NOT_ORG_NUMBER = "not_org_number"
DARK = "dark"
NUMBER_DEAD = "number_dead"
NUMBER_RESTRICTED = "number_restricted"
NUMBER_UNCLAIMED = "number_unclaimed"
NO_GROUPS_CAPABILITY = "no_groups_capability"
WINDOW_CLOSED = "window_closed"
TEMPLATE_NOT_APPROVED = "template_not_approved"
BAD_REQUEST = "bad_request"
DRIVER_UNSUPPORTED = "driver_unsupported"
DRIVER_UNAVAILABLE = "driver_unavailable"
RECORD_FAILED = "record_failed"
# The driver failures come from `reach/whatsapp.send_failure`:
# `send_retry`, `send_refused` and `send_unsure`.

#: The states of a dead number (§14.3). Not `LAPSE_STATES`: a lapse is the
#: loss of the claim, and a dead number is a wider set.
DEAD_STATES = frozenset({"disabled", "deleted", "offboarded", "disconnected"})
#: The states that send. NULL means that no event came since the connect.
LIVE_STATES = frozenset({None, "active", "scheduled_for_disable"})
#: Q-WB-3 is open. Until the owner answers, this state refuses each send.
RESTRICTED_STATE = "restricted"

#: The longest text of one Cloud API text message.
MAX_TEXT = 4096
_MAX_TEMPLATE_NAME = 512
_MAX_LANGUAGE = 32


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
    owner, the flag, the state, then the claim (§14.3 WB-1c)."""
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
    return None


def request_refusal(text_body: str | None, template: OrgTemplate | None) -> str | None:
    """Why the request itself is wrong, or None. Pure. One of a text or a
    template, never both and never neither."""
    if (text_body is None) == (template is None):
        return BAD_REQUEST
    if text_body is not None:
        if not isinstance(text_body, str) or not text_body.strip() \
                or len(text_body) > MAX_TEXT:
            return BAD_REQUEST
        return None
    if not isinstance(template, OrgTemplate):
        return BAD_REQUEST
    if not isinstance(template.name, str) or not template.name.strip() \
            or len(template.name) > _MAX_TEMPLATE_NAME:
        return BAD_REQUEST
    if not isinstance(template.language, str) or not template.language.strip() \
            or len(template.language) > _MAX_LANGUAGE:
        return BAD_REQUEST
    return None


def _is_uuid(value: Any) -> bool:
    try:
        uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return False
    return True


# ── The reads (the caller's session) ────────────────────────────────────────

_CHAT_SQL = """SELECT c.id, c.account_id, c.wa_chat_id, c.kind AS chat_kind,
       c.service_window_expires_at,
       a.organization_id, a.owner_kind, a.account_state, a.waba_verified_at,
       a.phone_number_id, a.provider
  FROM wa_chats c
  JOIN wa_accounts a ON a.id = c.account_id
 WHERE c.id = CAST(:chat_id AS uuid)"""

_TEMPLATE_SQL = """SELECT t.language FROM wa_templates t
 WHERE t.account_id = :account_id AND t.name = :name
   AND lower(replace(btrim(t.language), '-', '_')) = :language
   AND t.meta_status = 'approved'
 ORDER BY t.language
 LIMIT 1"""

# ── The write (a new short transaction of the same org) ─────────────────────

_INSERT_SQL = """INSERT INTO wa_messages
    (id, account_id, chat_id, wa_message_id, direction, sender, kind,
     body_text, quoted_wa_message_id, send_regime, template_name, sent_at)
  VALUES
    (:id, :account_id, :chat_id, :wamid, 'out', '{}'::jsonb, 'text',
     :body, :reply_to, :regime, :template, :sent_at)
  ON CONFLICT (account_id, wa_message_id) DO NOTHING"""

# SKIP LOCKED: a caller that holds the chat row (WB-5 moves its state) never
# makes the write wait on it. The caller then keeps the chat row up to date.
_CHAT_TOUCH_SQL = """UPDATE wa_chats SET last_message_at = :now, updated_at = now()
 WHERE id = (SELECT id FROM wa_chats WHERE id = :chat_id
             FOR NO KEY UPDATE SKIP LOCKED)"""

#: The longest wait of the write on a lock. The write runs on its own
#: connection, so a lock of the caller's open transaction could make it wait
#: for ever. After this time it fails, and the result says `record_failed`.
WRITE_LOCK_TIMEOUT = "10s"
_LOCK_TIMEOUT_SQL = "SELECT set_config('lock_timeout', :t, true)"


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
        await org_events.lock_outbound(db, account_id, [wamid])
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
    hit = (await db.execute(_sql(_TEMPLATE_SQL), {
        "account_id": str(row.account_id), "name": template.name,
        "language": org_events.language_key(template.language),
    })).fetchone()
    if hit is None:
        return TEMPLATE_NOT_APPROVED, None
    return None, str(hit.language)


# ── The one function ────────────────────────────────────────────────────────


async def send_from_org_number(
    db: Any, *, chat_id: str, text: str | None = None,
    template: OrgTemplate | None = None, reply_to: str | None = None,
) -> OrgSendResult:
    """Send one message on an org number, or refuse with a reason code.

    *db* is the caller's session, bound to its org. The function reads the
    chat and its account there, under RLS, so a chat of another org reads as
    ``not_found``. It never raises ``HTTPException``. §14.3 WB-1c lists the
    steps and the codes.

    ⚠️ The write runs on another connection. Call this with no ``FOR UPDATE``
    or ``FOR SHARE`` lock held on the chat or its account: the foreign key
    check of the INSERT waits on such a lock, and after
    :data:`WRITE_LOCK_TIMEOUT` the result says ``record_failed``. A plain
    UPDATE of the chat by the caller is safe.
    """
    from gateway.reach.whatsapp import send_failure
    from gateway.routes.whatsapp import core

    text_body = text
    bad = request_refusal(text_body, template)
    if bad is None and reply_to is not None and (
            not isinstance(reply_to, str) or not reply_to.strip()
            or len(reply_to) > _MAX_TEMPLATE_NAME):
        bad = BAD_REQUEST
    if bad is not None:
        return _refused(bad)
    if not _is_uuid(chat_id):
        # A cast error would abort the caller's transaction.
        return _refused(NOT_FOUND)

    row = (await db.execute(_sql(_CHAT_SQL), {"chat_id": str(chat_id)})).fetchone()
    if row is None:
        return _refused(NOT_FOUND)
    account_id, chat = str(row.account_id), str(row.id)
    regime = "template" if template is not None else "session"
    refusal, language = await _check(db, row, template)
    if refusal is not None:
        _log.info("whatsapp.org_send.refused", account_id=account_id,
                  chat_id=chat, reason=refusal)
        return _refused(refusal)

    try:
        provider, _store, _acc = await core._provider_for_account(db, account_id)
    except Exception as exc:  # the 404 of core, a decrypt or a credential error
        _log.warning("whatsapp.org_send.driver_unavailable", account_id=account_id,
                     chat_id=chat, error_class=type(exc).__name__)
        return _refused(DRIVER_UNAVAILABLE)

    try:
        if regime == "template":
            wamid = await provider.send_template(
                row.wa_chat_id, template.name, language or template.language,
                components=template.components)
        else:
            wamid = await provider.send_text(
                row.wa_chat_id, text_body, reply_to_wa_message_id=reply_to,
                preview_url=False)
    except Exception as exc:
        reason = send_failure(exc)
        # The class only. The error of the driver can hold Meta's answer,
        # and that answer can name the person.
        _log.warning("whatsapp.org_send.failed", account_id=account_id,
                     chat_id=chat, reason=reason, error_class=type(exc).__name__)
        return _refused(reason)
    if not isinstance(wamid, str) or not wamid.strip():
        # Meta answered, and the answer had no id. It may have the message.
        _log.warning("whatsapp.org_send.failed", account_id=account_id,
                     chat_id=chat, reason="send_unsure", error_class="no_wamid")
        return _refused("send_unsure")

    body = text_body if regime == "session" else f"[template: {template.name}]"
    try:
        early = await _record(
            organization_id=str(row.organization_id), account_id=account_id,
            chat_id=chat, phone_number_id=str(row.phone_number_id), wamid=wamid,
            body=body, reply_to=reply_to if regime == "session" else None,
            regime=regime,
            template_name=template.name if regime == "template" else None)
    except Exception as exc:
        # Meta has the message, and no row records it. Never send again.
        _log.error("whatsapp.org_send.record_failed", account_id=account_id,
                   chat_id=chat, regime=regime, error_class=type(exc).__name__)
        return OrgSendResult(sent=True, reason=RECORD_FAILED, wa_message_id=wamid,
                             send_regime=regime, recorded=False)
    _log.info("whatsapp.org_send.sent", account_id=account_id, chat_id=chat,
              regime=regime, early_statuses=early)
    return OrgSendResult(sent=True, wa_message_id=wamid, send_regime=regime,
                         recorded=True)


def _sql(statement: str) -> Any:
    """``sqlalchemy.text``, named apart from the *text* parameter."""
    return text(statement)
