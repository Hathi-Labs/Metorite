"""CRM · the thank-you mail of a web form: the block and the queue (CRM-FORMS S13b).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M12 and "S13 build
notes" B1 to B9. Task 5349, epic 4933. Migration 644. **No code here sends a
mail.** The send job of S13c (task 5350, N1 to N8) is ``form_mail_job.py``.
It runs its SQL on the queue through the functions of "The send job" below,
and it sends through ``routes/email/transport/send.py::send_plain_as_owner``.

**The block.** ``crm_forms.confirmation_mail`` holds one JSON object:

* ``enabled``, ``subject``, ``body`` and ``mailbox_account_id``: the keys of
  :class:`ConfirmationMailIn`, the part that a member sends.
* ``approved_by``, ``approved_at`` and ``approved_hash``: the approval (B2).
  The server writes them, and no body names them. :func:`mail_hash` is the
  one hash of the subject and the body. :func:`approved` is true only while
  the stored hash matches the text of now.

The mail is plain text with no visitor text (B3). Only ``{org}`` and
``{form}`` fill in. A subject holds no line break, so it cannot add a header.

``routes/crm/forms.py`` runs the member routes: the save (B1, B8) and
``POST /crm/forms/{id}/confirmation-mail/approve``. A change of the block
clears the approval.

**The queue** (:func:`enqueue`). ``public_form._store`` calls it inside the
savepoint of the submission, after the submission row, for the outcomes
``created``, ``linked`` and ``needs_fix``. It runs in its OWN savepoint, and
it never raises, so the answer to the visitor never changes (B3). In order:

1. The org is on ``CRM_FORMS_MAIL_ORGS`` (``flags.forms_mail_allowed``), and
   the block is on. Else nothing is written (B9).
2. The block is approved and names a mailbox, and the post holds an email.
   Else one ``skipped`` row with the reason.
3. ``pg_advisory_xact_lock`` on the org, then the suppression gate
   (``mail_suppression.is_suppressed``, B5) and the caps of B3 under the
   lock: 1 for each address and form in 24 hours, 3 for each address in the
   org in 24 hours, and 100 for each mailbox in 24 hours. Each count reads
   the rows that are not ``skipped``. A hit is one ``skipped`` row.
4. One ``queued`` row with the address, its hash and the mailbox.

A skipped row keeps no address and no hash. The queue never reads
``crm_consents`` or ``confirmed_at`` (B4): this one mail rests on D175.2.

**The opt-out link.** The job of S13c mints it with
``mail_suppression.mint_optout_link`` for each mail, and keeps the id in
``optout_link_id``. The enqueue mints no link, because a mint needs the
forms host, and a submission must never fail on it.

**The send job** (S13c). :func:`claim_due` takes one due row with ``FOR
UPDATE SKIP LOCKED``. :func:`hold` puts a row back in ``queued`` with the
back-off of N3. :func:`finish` ends a row. :func:`sweep` fails a row stuck in
``sending`` and drops a row older than 7 days. :func:`render_mail` fills the
subject and the body, and adds the footer with the opt-out link (N4).

**The waiting mail** (UX-8, FX-47). :func:`waiting_for_reconnect` counts
the ``queued`` rows that the send job paused with ``sign_in_failed`` at least
twice, for each private mailbox of one member. That code also marks a
timeout, a 429 or a 5xx, so a row shows only while the mailbox itself needs
a reconnect: ``email_ingestion.auth_failure.needs_reconnect``, the one rule
that the Email page reads too. :func:`my_waiting_mails` opens the session for the
needs source ``crm_forms``, which shows one bell row for each mailbox.

**Tenancy (R5).** The org is the org of the door row, or the org of the job
step. Each statement runs in the caller's ``tenant_session`` and names the
org too. This module is the ONE that runs SQL on ``crm_form_mails``. Fences:
``tests/unit/test_crm_thank_you_queue.py`` (R8) and
``tests/unit/test_crm_suppression.py`` (the callers of the gate).
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from email_ingestion.auth_failure import needs_reconnect
from gateway import mail_suppression
from gateway.routes.crm import flags, form_consent
from gateway.routes.email.mailbox_access import private_predicate
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

_log = get_logger("gateway.crm.form_mail")

#: The outcomes of a submission that may queue a mail.
ENQUEUE_OUTCOMES: frozenset[str] = frozenset({"created", "linked", "needs_fix"})

#: The caps of B3.
CAP_ADDRESS_FORM = 1
CAP_ADDRESS_ORG = 3
CAP_MAILBOX_DAY = 100

#: The longest subject and body.
SUBJECT_MAX = 150
BODY_MAX = 4000

#: The only merge fields (B3).
MERGE_FIELDS: tuple[str, ...] = ("{org}", "{form}")

#: The keys that a member sends. The approval keys are the server's.
INPUT_KEYS: tuple[str, ...] = ("enabled", "subject", "body", "mailbox_account_id")

#: Why a skipped row sends nothing.
SKIP_NOT_APPROVED = "not_approved"
SKIP_NO_MAILBOX = "no_mailbox"
SKIP_NO_EMAIL = "no_email"
SKIP_SUPPRESSED = "suppressed"
SKIP_CAP_FORM = "cap_address_form"
SKIP_CAP_ORG = "cap_address_org"
SKIP_CAP_MAILBOX = "cap_mailbox"

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BRACE_RE = re.compile(r"\{[^{}]*\}")


def _merge_ok(value: str) -> bool:
    """True when each ``{...}`` is a merge field and no brace stands alone."""
    if any(m not in MERGE_FIELDS for m in _BRACE_RE.findall(value)):
        return False
    rest = _BRACE_RE.sub("", value)
    return "{" not in rest and "}" not in rest


class ConfirmationMailIn(BaseModel):
    """The keys of the mail block that a member sends (CRM-M12)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    subject: str = Field(min_length=1, max_length=SUBJECT_MAX)
    body: str = Field(min_length=1, max_length=BODY_MAX)
    mailbox_account_id: str | None = None

    @field_validator("subject")
    @classmethod
    def _subject(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("The mail needs a subject.")
        if "\r" in value or "\n" in value or _CONTROL_RE.search(value):
            raise ValueError("A subject is one line of text.")
        if not _merge_ok(value):
            raise ValueError("Only {org} and {form} fill in.")
        return value

    @field_validator("body")
    @classmethod
    def _body(cls, value: str) -> str:
        value = value.replace("\r\n", "\n").strip()
        if not value:
            raise ValueError("The mail needs a body.")
        if "\r" in value or _CONTROL_RE.search(value):
            raise ValueError("The body is plain text.")
        if not _merge_ok(value):
            raise ValueError("Only {org} and {form} fill in.")
        return value

    @field_validator("mailbox_account_id")
    @classmethod
    def _mailbox(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(uuid.UUID(value))
        except ValueError:
            raise ValueError("This is not an id.") from None


# ── The block ───────────────────────────────────────────────────────────────


def mail_hash(subject: str, body: str) -> str:
    """The one hash of the approval (B2): the SHA-256 of the subject and the body."""
    seed = "crm-form-mail:v1:" + json.dumps([subject, body], ensure_ascii=False)
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def stored_block(value: Any) -> dict[str, Any] | None:
    """The stored block as a dict, or None. psycopg gives Python, asyncpg text."""
    if isinstance(value, str | bytes):
        value = json.loads(value)
    return value if isinstance(value, dict) else None


def input_of(block: dict[str, Any] | None) -> dict[str, Any] | None:
    """The member keys of a stored block, for the ``Form`` answer and a PATCH merge."""
    if block is None:
        return None
    return {
        "enabled": bool(block.get("enabled")),
        "subject": block.get("subject"),
        "body": block.get("body"),
        "mailbox_account_id": block.get("mailbox_account_id"),
    }


def approved(block: dict[str, Any] | None) -> bool:
    """True while the stored approval hash matches the subject and body of now."""
    if not block or not block.get("approved_hash"):
        return False
    subject, body = block.get("subject"), block.get("body")
    if not isinstance(subject, str) or not isinstance(body, str):
        return False
    return block["approved_hash"] == mail_hash(subject, body)


def approval_out(block: dict[str, Any] | None) -> dict[str, Any] | None:
    """``confirmation_mail_approval`` of the ``Form`` answer, or None."""
    if block is None:
        return None
    ok = approved(block)
    return {
        "approved": ok,
        "approved_by": block.get("approved_by") if ok else None,
        "approved_at": block.get("approved_at") if ok else None,
    }


def new_block(given: ConfirmationMailIn | None,
              stored: dict[str, Any] | None) -> dict[str, Any] | None:
    """The block to store for a save. The same member keys keep the stored
    approval. Any change clears it (B2)."""
    if given is None:
        return None
    keys = given.model_dump()
    if stored is not None and input_of(stored) == keys:
        return stored
    return {**keys, "approved_by": None, "approved_at": None, "approved_hash": None}


def approve_block(block: dict[str, Any], member: str) -> dict[str, Any]:
    """The block with the approval of *member* now (B2)."""
    return {
        **block,
        "approved_by": member,
        "approved_at": datetime.now(UTC).isoformat(),
        "approved_hash": mail_hash(str(block["subject"]), str(block["body"])),
    }


_OWNS_MAILBOX_SQL = (
    "SELECT 1 FROM email_accounts WHERE id = CAST(:id AS uuid) AND "
    + private_predicate(uid="uid")
)


async def owns_mailbox(db: Any, account_id: str, member: str) -> bool:
    """True when *member* owns the private mailbox *account_id* in the bound
    org (B1). A shared mailbox never passes (SM-3 to SM-9 own that)."""
    row = (await db.execute(text(_OWNS_MAILBOX_SQL), {"id": account_id, "uid": member})).first()
    return row is not None


# ── The queue ───────────────────────────────────────────────────────────────

_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"

_COUNTS_SQL = (
    "SELECT count(*) FILTER (WHERE form_id = CAST(:f AS uuid) AND address_hash = :h) AS form_n, "
    "count(*) FILTER (WHERE address_hash = :h) AS org_n, "
    "count(*) FILTER (WHERE mailbox_account_id = CAST(:m AS uuid)) AS mailbox_n "
    "FROM crm_form_mails WHERE organization_id = CAST(:o AS uuid) "
    "AND status <> 'skipped' AND created_at > now() - interval '24 hours' "
    "AND (address_hash = :h OR mailbox_account_id = CAST(:m AS uuid))"
)

_INSERT_SQL = (
    "INSERT INTO crm_form_mails (organization_id, form_id, submission_id, status, "
    "skip_reason, mailbox_account_id, to_address, address_hash) VALUES (CAST(:o AS uuid), "
    "CAST(:f AS uuid), CAST(:s AS uuid), :status, :reason, CAST(:m AS uuid), :to, :h)"
)


def lock_key(org: str) -> str:
    """The advisory lock key of the caps of one org."""
    return f"crm-form-mail:{org}"


async def _row(db: Any, org: str, form_id: str, submission_id: str, *, status: str,
               reason: str | None = None, mailbox: str | None = None,
               to: str | None = None, h: str | None = None) -> str:
    await db.execute(text(_INSERT_SQL), {
        "o": org, "f": form_id, "s": submission_id, "status": status, "reason": reason,
        "m": mailbox, "to": to, "h": h,
    })
    return reason or status


async def _decide(db: Any, org: str, form: Any, submission_id: str,
                  fields: list[dict[str, Any]], answers: dict[str, Any]) -> str | None:
    if not flags.forms_mail_allowed(org):
        return None
    block = stored_block(getattr(form, "confirmation_mail", None))
    if not block or not block.get("enabled"):
        return None
    fid = str(form.id)

    async def skip(reason: str) -> str:
        return await _row(db, org, fid, submission_id, status="skipped", reason=reason,
                          mailbox=block.get("mailbox_account_id"))

    if not approved(block):
        return await skip(SKIP_NOT_APPROVED)
    mailbox = block.get("mailbox_account_id")
    if not mailbox:
        return await skip(SKIP_NO_MAILBOX)
    raw = form_consent.first_answer(fields, answers, "email")
    try:
        address = mail_suppression.normalize_address(raw or "")
        h = mail_suppression.address_hash(org, address)
    except mail_suppression.AddressInvalid:
        return await skip(SKIP_NO_EMAIL)
    await db.execute(text(_LOCK_SQL), {"k": lock_key(org)})
    if await mail_suppression.is_suppressed(db, org, address):
        return await skip(SKIP_SUPPRESSED)
    counts = (await db.execute(text(_COUNTS_SQL), {
        "o": org, "f": fid, "h": h, "m": mailbox})).first()
    if int(counts.form_n or 0) >= CAP_ADDRESS_FORM:
        return await skip(SKIP_CAP_FORM)
    if int(counts.org_n or 0) >= CAP_ADDRESS_ORG:
        return await skip(SKIP_CAP_ORG)
    if int(counts.mailbox_n or 0) >= CAP_MAILBOX_DAY:
        return await skip(SKIP_CAP_MAILBOX)
    return await _row(db, org, fid, submission_id, status="queued", mailbox=mailbox,
                      to=address, h=h)


async def enqueue(db: Any, org: str, form: Any, submission_id: str, outcome: str,
                  fields: list[dict[str, Any]], answers: dict[str, Any]) -> str | None:
    """Queue the thank-you mail of one stored submission, or skip it.

    Returns ``queued``, the skip reason, or None when nothing was written. It
    runs in its own savepoint and NEVER raises: a fault rolls back its own
    write only, and the submission stays (B3, the answer never changes)."""
    if outcome not in ENQUEUE_OUTCOMES:
        return None
    try:
        async with db.begin_nested():
            result = await _decide(db, str(org), form, submission_id, fields, answers)
    except Exception as exc:  # the answer to the visitor never changes (B3)
        _log.warning("crm.form_mail.enqueue_failed", form_id=str(getattr(form, "id", "")),
                     error_class=type(exc).__name__)
        return None
    if result is not None:
        _log.info("crm.form_mail.enqueued", form_id=str(form.id), result=result)
    return result


# ── The send job (S13c) ─────────────────────────────────────────────────────

#: A row in ``sending`` for this long is ``failed`` with ``send_unknown`` (N3).
STUCK_MINUTES = 15
#: A row older than this from ``created_at`` is ``dropped`` (N3, FX-47).
EXPIRE_DAYS = 7
#: The longest back-off, in minutes (N3).
BACKOFF_MAX_MINUTES = 360

#: The claim of the send job (crm_conversational.md "The send claim").
_CLAIM_SQL = (
    "UPDATE crm_form_mails SET status = 'sending', claimed_at = now(), "
    "attempts = attempts + 1 WHERE organization_id = CAST(:o AS uuid) AND id IN ("
    "SELECT id FROM crm_form_mails WHERE organization_id = CAST(:o AS uuid) "
    "AND status = 'queued' AND next_attempt_at <= now() "
    "ORDER BY next_attempt_at LIMIT 1 FOR UPDATE SKIP LOCKED) "
    "RETURNING id, form_id, mailbox_account_id, to_address, attempts"
)

_FORM_SQL = (
    "SELECT name, deleted_at, privacy_contact, confirmation_mail, status, door_id FROM crm_forms "
    "WHERE organization_id = CAST(:o AS uuid) AND id = CAST(:f AS uuid)"
)

_MAILBOX_SQL = (
    "SELECT user_id FROM email_accounts "
    "WHERE organization_id = CAST(:o AS uuid) AND id = CAST(:id AS uuid)"
)

_LINK_SQL = (
    "UPDATE crm_form_mails SET optout_link_id = CAST(:l AS uuid) "
    "WHERE organization_id = CAST(:o AS uuid) AND id = CAST(:id AS uuid)"
)

_HOLD_SQL = (
    "UPDATE crm_form_mails SET status = 'queued', claimed_at = NULL, "
    "next_attempt_at = now() + make_interval(mins => :mins), error_code = :code "
    "WHERE organization_id = CAST(:o AS uuid) AND id = CAST(:id AS uuid) "
    "AND status = 'sending'"
)

_FINISH_SQL = (
    "UPDATE crm_form_mails SET status = CAST(:st AS text), error_code = :code, "
    "sent_at = CASE WHEN CAST(:st AS text) = 'sent' THEN now() END "
    "WHERE organization_id = CAST(:o AS uuid) AND id = CAST(:id AS uuid) "
    "AND status = 'sending' RETURNING id"
)

_SWEEP_STUCK_SQL = (
    "UPDATE crm_form_mails SET status = 'failed', error_code = 'send_unknown' "
    "WHERE organization_id = CAST(:o AS uuid) AND status = 'sending' "
    "AND claimed_at < now() - make_interval(mins => :mins) RETURNING id"
)

_SWEEP_OLD_SQL = (
    "UPDATE crm_form_mails SET status = 'dropped' "
    "WHERE organization_id = CAST(:o AS uuid) AND status = 'queued' "
    "AND created_at < now() - make_interval(days => :days) RETURNING id"
)


def backoff_minutes(attempts: int) -> int:
    """The wait before the next try: the smaller of 2 to the power *attempts*
    minutes and 6 hours (N3)."""
    n = max(0, int(attempts))
    return BACKOFF_MAX_MINUTES if n >= 9 else min(2 ** n, BACKOFF_MAX_MINUTES)


async def claim_due(db: Any, org: str) -> Any | None:
    """One due row of *org*, moved to ``sending`` with ``attempts + 1``, or
    None. The caller commits before any provider call."""
    return (await db.execute(text(_CLAIM_SQL), {"o": org})).first()


async def read_form(db: Any, org: str, form_id: str) -> Any | None:
    """The form of a queue row: its name, delete time, contact, block, status
    and door."""
    return (await db.execute(text(_FORM_SQL), {"o": org, "f": form_id})).first()


async def mailbox_owner(db: Any, org: str, account_id: str) -> str | None:
    """The ``user_id`` of the mailbox in *org*, or None when it is gone."""
    row = (await db.execute(text(_MAILBOX_SQL), {"o": org, "id": account_id})).first()
    return str(row.user_id) if row is not None and row.user_id else None


async def set_link(db: Any, org: str, row_id: str, link_id: str) -> None:
    """Keep the id of the opt-out link of the mail (N6)."""
    await db.execute(text(_LINK_SQL), {"o": org, "id": row_id, "l": link_id})


async def hold(db: Any, org: str, row_id: str, attempts: int, code: str) -> None:
    """Put a row in ``sending`` back in ``queued`` with the back-off of N3."""
    await db.execute(text(_HOLD_SQL), {
        "o": org, "id": row_id, "mins": backoff_minutes(attempts), "code": code})


async def finish(db: Any, org: str, row_id: str, status: str, code: str | None) -> bool:
    """End a row in ``sending`` as ``sent`` or ``failed``. False when the row
    was not in ``sending`` (the sweep ended it first)."""
    if status not in ("sent", "failed"):
        raise ValueError("a row ends sent or failed")
    row = (await db.execute(text(_FINISH_SQL), {
        "o": org, "id": row_id, "st": status, "code": code})).first()
    return row is not None


async def sweep(db: Any, org: str) -> list[str]:
    """Fail each row in ``sending`` for more than 15 minutes, and drop each
    ``queued`` row older than 7 days (N3). Returns the ids that failed."""
    stuck = (await db.execute(text(_SWEEP_STUCK_SQL), {
        "o": org, "mins": STUCK_MINUTES})).fetchall()
    await db.execute(text(_SWEEP_OLD_SQL), {"o": org, "days": EXPIRE_DAYS})
    return [str(r.id) for r in stuck]


# ── The delete of one submission (CRM-M10-UX-7b, task 5017) ─────────────────

#: The mail row of one submission, in any status (owner answer D1).
_DELETE_FOR_SUBMISSION_SQL = (
    "DELETE FROM crm_form_mails WHERE organization_id = CAST(:o AS uuid) "
    "AND submission_id = CAST(:s AS uuid)"
)


async def delete_for_submission(db: Any, org: str, submission_id: str) -> int:
    """Delete the mail row of one submission in the caller's transaction, and
    return the count (0 or 1). ``form_erase.py`` calls it before it deletes
    the submission row, because the key of the mail row is ON DELETE NO ACTION.

    A row in ``sending`` goes too. Then :func:`finish` finds no row, so the
    send job writes no status and no audit row for it."""
    res = await db.execute(text(_DELETE_FOR_SUBMISSION_SQL), {"o": org, "s": submission_id})
    return int(res.rowcount or 0)


# ── The mail that waits for a reconnect (UX-8, FX-47) ───────────────────────

#: The error code of a send that did not start (``transport/send.py``). It
#: also marks a timeout, a 429 or a 5xx, so it alone never means "reconnect".
WAIT_CODE = "sign_in_failed"
#: A row counts after this many claims. A claim counts a pause too.
WAIT_MIN_ATTEMPTS = 2

#: The waiting rows of the PRIVATE mailboxes of one member, one row for each
#: mailbox. The private predicate of the mailbox seam keeps out a shared box
#: and the box of another member. Each table names the org (R5). The SQL
#: keeps a mailbox in ``sync_status = 'error'`` only, and the caller applies
#: the full rule of ``needs_reconnect`` to ``sync_status`` and ``sync_error``.
_WAITING_SQL = (
    "SELECT m.mailbox_account_id AS mailbox_id, a.email_address AS address, "
    "a.sync_status, a.sync_error, "
    "count(*) AS waiting, max(m.created_at) AS last_at FROM crm_form_mails m "
    "JOIN email_accounts a ON a.id = m.mailbox_account_id "
    "AND a.organization_id = m.organization_id "
    "WHERE m.organization_id = CAST(:o AS uuid) AND a.organization_id = CAST(:o AS uuid) "
    "AND m.status = 'queued' AND m.status <> 'skipped' AND m.error_code = :code "
    "AND m.attempts >= :tries AND m.created_at > now() - make_interval(days => :days) "
    "AND a.sync_status = 'error' AND "
    + private_predicate("a", uid="uid")
    + " GROUP BY m.mailbox_account_id, a.email_address, a.sync_status, a.sync_error "
    "ORDER BY last_at DESC, m.mailbox_account_id LIMIT :limit"
)


async def waiting_for_reconnect(db: Any, org: str, member: str, *,
                                limit: int) -> list[dict[str, Any]]:
    """The thank-you mails of *org* that wait for *member* to reconnect a
    private mailbox, one dict for each mailbox (UX-8, FX-47).

    A mailbox counts only while ``needs_reconnect`` holds for it, the rule
    of the Email page banner. A reconnect clears ``sync_status`` and
    ``sync_error`` (``transport/oauth.py``), so the mailbox leaves at once.

    Each dict is ``{mailbox_id, address, waiting, last_at}``. ``address`` is
    the address of the mailbox, the member's own text. No key holds the
    address of a visitor or the text of a mail."""
    rows = (await db.execute(text(_WAITING_SQL), {
        "o": org, "uid": member, "code": WAIT_CODE, "tries": WAIT_MIN_ATTEMPTS,
        "days": EXPIRE_DAYS, "limit": max(1, int(limit)),
    })).fetchall()
    return [{"mailbox_id": str(r.mailbox_id), "address": r.address,
             "waiting": int(r.waiting), "last_at": r.last_at} for r in rows
            if needs_reconnect(r.sync_status, r.sync_error)]


async def my_waiting_mails(user: Any, *, limit: int) -> list[dict[str, Any]]:
    """The waiting mails of the caller (UX-8). The needs source ``crm_forms``
    calls it, and it is the only caller. It opens ONE tenant session, and the
    org is the bound one, never a request value. With ``CRM_FORMS_MAIL_ORGS``
    off for the org, it reads nothing."""
    from acb_common.db import current_tenant
    from gateway.db import tenant_session

    member = str(getattr(user, "email", "") or "")
    if not member or not flags.forms_mail_allowed(getattr(user, "organization_id", None)):
        return []
    async with tenant_session() as db:
        org = current_tenant()
        if not org:
            return []
        return await waiting_for_reconnect(db, str(org), member, limit=limit)


_FILL_RE = re.compile(r"\{(org|form)\}")
_LINE_RE = re.compile(r"[\x00-\x1f\x7f]+")


def _fill(value: str, org_name: str, form_name: str, *, one_line: bool) -> str:
    """Fill ``{org}`` and ``{form}`` in one pass, so a name that holds a merge
    field stays text. A fill-in of a subject holds no line break."""
    names = {"org": org_name, "form": form_name}
    if one_line:
        names = {k: _LINE_RE.sub(" ", v).strip() for k, v in names.items()}
    return _FILL_RE.sub(lambda m: names[m.group(1)], value)


def render_mail(block: dict[str, Any], org_name: str, form_name: str,
                optout_url: str) -> tuple[str, str]:
    """The subject and the plain-text body of one thank-you mail (N4).

    Only ``{org}`` and ``{form}`` fill in (B3). The mail holds no visitor
    text. The footer names the org and holds the opt-out link."""
    org = _LINE_RE.sub(" ", str(org_name or "")).strip() or "the sender"
    form = _LINE_RE.sub(" ", str(form_name or "")).strip()
    subject = _fill(str(block["subject"]), org, form, one_line=True)
    body = _fill(str(block["body"]), org, form, one_line=False)
    footer = (f"--\n{org} sent you this mail because you filled in a form of {org}.\n"
              f"To get no more mail like this from {org}, open this link:\n{optout_url}")
    return subject, f"{body}\n\n{footer}\n"


__all__ = [
    "BODY_MAX",
    "CAP_ADDRESS_FORM",
    "CAP_ADDRESS_ORG",
    "CAP_MAILBOX_DAY",
    "ENQUEUE_OUTCOMES",
    "INPUT_KEYS",
    "MERGE_FIELDS",
    "SUBJECT_MAX",
    "ConfirmationMailIn",
    "approval_out",
    "approve_block",
    "approved",
    "backoff_minutes",
    "claim_due",
    "delete_for_submission",
    "enqueue",
    "finish",
    "hold",
    "input_of",
    "lock_key",
    "mail_hash",
    "mailbox_owner",
    "my_waiting_mails",
    "new_block",
    "owns_mailbox",
    "read_form",
    "render_mail",
    "set_link",
    "stored_block",
    "sweep",
    "waiting_for_reconnect",
]
