"""WS-20 WA-C4a — a WhatsApp number whose stored token Meta refuses.

Spec: ``project-docs/specs/whatsapp_message_manager.md`` §12.4.2. Task 664.

A call with a STORED token can meet Graph error 190. Then :func:`note_refusal`
marks the row of that number: ``sync_status`` ``reauth_needed`` and
``sync_error`` ``token_refused``. The next call stops before it decrypts
(``core._provider_for_account``), until a new token is saved in place.

The rules:

* **One classifier.** ``whatsapp_ingestion.providers.failure.token_refusal``.
  This module reads its answer and compares no code of Meta.
* **Only a stored token marks.** The driver carries ``account_ref``, and only
  ``core._provider_for_account`` sets it. The check of a new token has none.
* **Its own transaction.** The mark opens its own ``tenant_session`` of the
  org of the row. The caller calls it AFTER its own session closed, so a
  rollback of the caller keeps the mark, and no call needs two connections.
* **The exact token.** The UPDATE matches the ciphertext that the call used.
  Each save gives a new ciphertext, so a late failure of an old token matches
  no row, also when the two UPDATEs run at the same time.
* **Dark.** :func:`reauth_enabled` is the one reader of
  ``WHATSAPP_REAUTH_ORGS``. Off, nothing is marked and no call is refused.
  The two connect statements that clear a mark do not read the flag.
* **The bell and the screens** (WA-C4b, task 6693). :func:`marked_numbers` is
  the one read of the bell, and ``shell/needs.py`` calls it behind the flag.
  :func:`needs_reconnect` is the one test of a row for a screen. It reads no
  flag, so a number that is marked shows it after a flip back too.
* **No text of Meta.** No line, answer or column gets a token, a ciphertext or
  the text of Meta. A line holds the account id, two numbers and the outcome.

Fences: ``tests/unit/test_wa_reauth.py`` and ``tests/unit/test_wa_reauth_r8.py``.
"""

from __future__ import annotations

from typing import Any

from acb_common import get_logger, get_settings
from fastapi import HTTPException
from gateway.db import current_tenant, tenant_session
from sqlalchemy import text
from whatsapp_ingestion.providers.base import AccountRef
from whatsapp_ingestion.providers.factory import retired_reason
from whatsapp_ingestion.providers.failure import TokenRefusal, token_refusal

_log = get_logger("gateway.whatsapp.reauth")

# ── The state ───────────────────────────────────────────────────────────────

#: The ``sync_status`` of a number whose token Meta refused.
REAUTH_NEEDED = "reauth_needed"
#: The fixed ``sync_error`` of that state. Never the text of Meta.
TOKEN_REFUSED = "token_refused"

# ── The outcomes of `note_refusal` ──────────────────────────────────────────

#: The error is no refused token, or the token is not stored, or the flag is
#: off. The caller acts as it did before.
NOT_REFUSED = "not_refused"
#: The number is marked.
MARKED = "marked"
#: Meta refused an old token. A new one was saved during the call.
STALE = "stale"
#: Meta refused the token, and the write of the mark failed. The next call
#: tries again. The caller acts as for ``marked``.
MARK_FAILED = "mark_failed"

# ── The words (§12.4.2) ─────────────────────────────────────────────────────

WORDS_SEND = (
    "WhatsApp no longer accepts the sign-in for this number, so nothing was "
    "sent. Connect it again in WhatsApp, Numbers. Your chats stay.")
WORDS_SEND_STALE = "This number was just connected again. Send your message again."
WORDS_CALL = (
    "WhatsApp no longer accepts the sign-in for this number. Connect it again "
    "in WhatsApp, Numbers.")
#: The stored sign-in does not decrypt: a key on our side is wrong. No words here send
#: the member to "Connect again": only a marked number can, and a Disconnect deletes
#: the chats.
WORDS_UNREADABLE = (
    "We can't read the saved sign-in for this number, so this did not go through. "
    "Contact support. Do not disconnect the number, because that deletes its chats.")
WORDS_NEW_TOKEN = "Meta did not accept this token. Make a new one and try again."


class NumberNeedsReauth(HTTPException):
    """The 409 of a call on a marked number. No token was decrypted, and no
    call went to Meta."""

    def __init__(self) -> None:
        super().__init__(status_code=409, detail=WORDS_CALL)


class SignInUnreadable(HTTPException):
    """The 503 of a stored sign-in that does not decrypt. No call went to Meta."""

    def __init__(self) -> None:
        super().__init__(status_code=503, detail=WORDS_UNREADABLE)


# ── The flag ────────────────────────────────────────────────────────────────


def reauth_enabled(organization_id: str | None) -> bool:
    """True when ``WHATSAPP_REAUTH_ORGS`` holds *organization_id*, or ``*``.

    The one reader of the flag. It reads the settings on each call, so a
    SIGHUP reload applies a change. Empty, the default, is off for each org."""
    if not organization_id:
        return False
    raw = str(get_settings().whatsapp_reauth_orgs or "")
    orgs = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in orgs or str(organization_id).strip().lower() in orgs


def is_held(row: Any) -> bool:
    """True when the calls of this account row must stop: it is marked, and
    the flag holds its org. *row* has ``sync_status`` and ``organization_id``."""
    return (getattr(row, "sync_status", None) == REAUTH_NEEDED
            and reauth_enabled(str(getattr(row, "organization_id", None) or "")))


def needs_reconnect(row: Any) -> bool:
    """True when a screen must say that this number needs a new sign-in.
    A retired number (FO-70d) says that it is retired and not this. *row* has
    ``sync_status`` and ``provider``."""
    return (getattr(row, "sync_status", None) == REAUTH_NEEDED
            and retired_reason(getattr(row, "provider", None)) is None)


def new_token_words(exc: BaseException) -> str | None:
    """The fixed words when Meta refuses a NEW token in a connect of an org of
    the flag, else None. It marks nothing: a new token is not stored."""
    if token_refusal(exc) is None or not reauth_enabled(current_tenant()):
        return None
    return WORDS_NEW_TOKEN


# ── The mark ────────────────────────────────────────────────────────────────

# `updated_at` moves on the first mark only. The `credentials_encrypted` match
# is the race guard, so it must stay in this WHERE and never in a read before.
_MARK_SQL = f"""UPDATE wa_accounts
    SET sync_status = '{REAUTH_NEEDED}', sync_error = '{TOKEN_REFUSED}',
        updated_at = CASE WHEN sync_status = '{REAUTH_NEEDED}'
                          THEN updated_at ELSE now() END
  WHERE id = CAST(:id AS uuid) AND provider = 'cloud_api'
    AND credentials_encrypted = :used
  RETURNING id"""


def _refused(exc: BaseException, source: Any) -> tuple[TokenRefusal, AccountRef] | None:
    ref = source if isinstance(source, AccountRef) else getattr(source, "account_ref", None)
    if not isinstance(ref, AccountRef) or not reauth_enabled(ref.organization_id):
        return None
    refusal = token_refusal(exc)
    return None if refusal is None else (refusal, ref)


def is_refusal(exc: BaseException, source: Any) -> bool:
    """True when :func:`note_refusal` would act on *exc*. It writes nothing.
    For a caller that still has a session open and must close it first."""
    return _refused(exc, source) is not None


async def note_refusal(exc: BaseException, source: Any) -> str:
    """Mark the number of *source* when *exc* says that Meta refused its
    stored token. *source* is the driver of the call, or its ``AccountRef``.

    Call it with no open session of your own. Returns one of the four
    outcomes above. It never raises, except a cancel."""
    hit = _refused(exc, source)
    if hit is None:
        return NOT_REFUSED
    refusal, ref = hit
    ids = {"account_id": ref.account_id, "meta_code": refusal.code,
           "meta_subcode": refusal.subcode}
    try:
        async with tenant_session(ref.organization_id) as db:
            row = (await db.execute(text(_MARK_SQL), {
                "id": ref.account_id, "used": ref.ciphertext})).fetchone()
    except Exception as err:
        # The class only. A database error can show the parameters.
        _log.error("whatsapp.reauth.refused", outcome=MARK_FAILED,
                   error_class=type(err).__name__, **ids)
        return MARK_FAILED
    outcome = STALE if row is None else MARKED
    _log.warning("whatsapp.reauth.refused", outcome=outcome, **ids)
    return outcome


# ── The bell (WA-C4b) ───────────────────────────────────────────────────────

# `updated_at` is the time of the first mark, so a second read gives the same
# row. The provider is the one that the mark writes, so a retired number gives
# no row. RLS holds the org.
_MARKED_SQL = f"""SELECT id, owner_kind, display_name, phone_number, updated_at
    FROM wa_accounts
   WHERE sync_status = '{REAUTH_NEEDED}' AND provider = 'cloud_api'
     AND ((owner_kind = 'member' AND user_id = :me)
          OR (owner_kind = 'org' AND CAST(:company AS boolean)))
   ORDER BY updated_at, id
   LIMIT :limit"""


async def marked_numbers(organization_id: str, *, email: str, company: bool,
                         limit: int) -> list[Any]:
    """The marked numbers of the org that *email* must hear of, the oldest
    mark first: the member's own numbers, and the company numbers only when
    *company* is true. The number of another member is never in it.

    The caller checks :func:`reauth_enabled` first, so an org that is off the
    flag sends no SQL."""
    async with tenant_session(organization_id) as db:
        return list((await db.execute(text(_MARKED_SQL), {
            "me": email, "company": company, "limit": limit})).fetchall())
