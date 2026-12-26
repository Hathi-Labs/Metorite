"""CRM · the job that sends the queued thank-you mail (CRM-FORMS S13c).

Spec: ``project-docs/specs/crm_conversational.md`` "S13 build notes" B1 to
B9 and "S13c build notes" N1 to N8. Task 5350, epic 4933. No migration: the
queue of migration 644 holds every column.

**The mechanism (N1).** One ``asyncio`` task with its own ``_stopping``
event, on the pattern of ``routes/email/automation/send_later.py``. ``main.py``
starts it and stops it with no condition. The flag check sits inside the
tick: :func:`run_tick` sends nothing unless ``flags.forms_mail_allowed(org)``
is true. That check is the guard that keeps a mail from a real person while
``CRM_FORMS_MAIL_ORGS`` is empty. This loop is a recorded exemption from the
one recurring seam of ``docs/job_queue.md`` §5c, and ``send_later`` is the
precedent.

**One row at a time.** :func:`_prepare` claims one due row in its own
``tenant_session(org)``, runs the checks of N2 in that transaction, mints
the opt-out link (N6), and commits. Only then does a provider call start.
So two workers never take one row.

**The checks (N2).** A pause keeps the row ``queued`` with the back-off of
N3: the flag is off, the block is off, the hash no longer matches, the org
is in Mirror mode, or the form has no ``privacy_contact``. An end makes the
row ``failed`` with an ``error_code``, and it never retries: the form is
deleted, our own staff took it down (task 5900), the address is suppressed, the mailbox is deleted or is not the
private mailbox of the approver, or the owner is not active in this org. A
closed form still sends (B9). This module never reads the consent record (B4).

**The owner (N5).** The owner is ``email_accounts.user_id`` of the mailbox.
It must be the approver of the block, and :func:`send_later._member` must
resolve it as an active member whose home org is this org. A read failure of
the directory is a pause with back-off.

**The send (N4).** ``transport/send.py::send_plain_as_owner`` sends the plain
text as the owner. A failure before the send call is a pause with back-off.
A raise after the send call starts is ``failed`` with ``send_unknown``, and it
never retries (B8).

**The audit (N7).** One ``acb_audit`` row for each row that ends ``sent`` or
``failed``: the row id, the status and the ``error_code``. No address, no text.

**Tenancy (R5).** The org list is the one unbound read,
``email_ingestion.scheduler._list_organizations``. Each step binds the org
and opens ``tenant_session(org)``. ``form_mail.py`` holds every statement on
the queue, and each names the org. Fences:
``tests/unit/test_crm_thank_you_send.py`` and
``tests/unit/test_crm_thank_you_send_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from email.utils import getaddresses
from typing import Any

from acb_common import get_logger
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway import mail_suppression, public_door
from gateway.routes.crm import flags, form_consent, form_mail
from gateway.routes.crm.core import is_mirror_mode

_log = get_logger("gateway.crm.form_mail_job")

#: Seconds between two ticks of the job.
TICK_SECONDS = 60
#: The most rows that one org takes in one tick.
BATCH = 20
#: The seconds that a stop waits for a tick in progress.
STOP_GRACE_SECONDS = 30

#: The codes of a pause (N2). The row stays ``queued``.
PAUSE_MAIL_OFF = "mail_off"
PAUSE_BLOCK_OFF = "block_off"
PAUSE_NOT_APPROVED = "not_approved"
PAUSE_MIRROR = "mirror_mode"
PAUSE_NO_CONTACT = "no_privacy_contact"
PAUSE_NO_HOST = "forms_host_missing"
PAUSE_READ_FAILED = "read_failed"

#: The codes of an end (N2). The row is ``failed``.
END_FORM_DELETED = "form_deleted"
END_FORM_TAKEN_DOWN = "form_taken_down"
END_SUPPRESSED = "suppressed"
END_BAD_ADDRESS = "bad_address"
END_MAILBOX_CHANGED = "mailbox_changed"
END_MAILBOX_DELETED = "mailbox_deleted"
END_NOT_OWNER = "not_mailbox_owner"
END_OWNER_INACTIVE = "owner_inactive"
END_SEND_UNKNOWN = "send_unknown"

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


@dataclass(frozen=True)
class _Ready:
    """A claimed row that passed the checks, with its mail."""

    row_id: str
    attempts: int
    owner: str
    account_id: str
    to: str
    subject: str
    body: str


@dataclass(frozen=True)
class _Done:
    """A claimed row that the claim transaction paused or ended."""

    row_id: str
    status: str
    code: str


def _any_org_listed() -> bool:
    """False while ``CRM_FORMS_MAIL_ORGS`` is empty, so a dark tick reads nothing."""
    return flags.forms_mail_listed()


async def _orgs() -> list[str]:
    from email_ingestion.scheduler import _list_organizations

    return await _list_organizations()


def _audit(org: str, row_id: str, status: str, code: str | None) -> None:
    """One audit line for a row that ended (N7). A backend that is down
    never changes the row."""
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(
            actor="job:crm.form_mail",
            action=f"crm.form_mail.{status}",
            target=f"crm_form_mail:{row_id}",
            payload={"organization_id": org, "row_id": row_id, "status": status,
                     "error_code": code},
            organization_id=org,
        ))
    except Exception as exc:
        _log.warning("crm.form_mail.audit_failed", error=type(exc).__name__)


async def _sweep(org: str) -> None:
    async with tenant_session(org) as db:
        failed = await form_mail.sweep(db, org)
    for row_id in failed:
        _audit(org, row_id, "failed", END_SEND_UNKNOWN)


async def _mirror(org: str) -> bool:
    async with tenant_session(org) as db:
        return await is_mirror_mode(db, org)


def bare_address(stored: str) -> str | None:
    """The one bare ``local@domain`` that the mail goes to, or None.

    The stored text must be a plain address that the suppression list reads as
    one address and that a mail header reads as the same one address. A row
    that S13b queued before ``normalize_address`` was strict can hold another
    spelling. Such a row ends ``bad_address`` and sends nothing."""
    try:
        norm = mail_suppression.normalize_address(stored)
    except mail_suppression.AddressInvalid:
        return None
    if getaddresses([norm]) != [("", norm)]:
        return None
    return norm


async def _checks(db: Any, org: str, row: Any) -> tuple[str, str] | _Ready:
    """The checks of N2 for one claimed row, in the claim transaction.
    Returns ``(status, code)`` for a pause or an end, or the mail."""
    row_id = str(row.id)
    if not flags.forms_mail_allowed(org):
        return "queued", PAUSE_MAIL_OFF
    form = await form_mail.read_form(db, org, str(row.form_id))
    if form is None or form.deleted_at is not None:
        return "failed", END_FORM_DELETED
    if await _taken_down(db, form):
        return "failed", END_FORM_TAKEN_DOWN
    block = form_mail.stored_block(form.confirmation_mail)
    if not block or not block.get("enabled"):
        return "queued", PAUSE_BLOCK_OFF
    if not form_mail.approved(block):
        return "queued", PAUSE_NOT_APPROVED
    if not str(form.privacy_contact or "").strip():
        return "queued", PAUSE_NO_CONTACT
    if await is_mirror_mode(db, org):
        return "queued", PAUSE_MIRROR
    account = str(row.mailbox_account_id)
    if str(block.get("mailbox_account_id") or "") != account:
        return "failed", END_MAILBOX_CHANGED
    to = bare_address(str(row.to_address))
    if to is None:
        return "failed", END_BAD_ADDRESS
    if await mail_suppression.is_suppressed(db, org, to):
        return "failed", END_SUPPRESSED
    owner = await form_mail.mailbox_owner(db, org, account)
    if owner is None:
        return "failed", END_MAILBOX_DELETED
    approver = str(block.get("approved_by") or "")
    if owner.strip().lower() != approver.strip().lower() or not await form_mail.owns_mailbox(
            db, account, owner):
        return "failed", END_NOT_OWNER
    try:
        link_id, url = await _mint(db, org, to)
    except RuntimeError:
        return "queued", PAUSE_NO_HOST
    await form_mail.set_link(db, org, row_id, link_id)
    org_name = await form_consent.org_name(db, org)
    subject, body = form_mail.render_mail(block, org_name, str(form.name or ""), url)
    return _Ready(row_id=row_id, attempts=int(row.attempts), owner=owner, account_id=account,
                  to=to, subject=subject, body=body)


async def _taken_down(db: Any, form: Any) -> bool:
    """True for a form that our own staff took off the public host
    (``forms.take_down``). A close by the company keeps the door, and its mails
    still go (B9). Only a takedown closes the form and the door."""
    return (form.status == "closed" and form.door_id is not None
            and not await public_door.door_open(db, str(form.door_id)))


async def _mint(db: Any, org: str, address: str) -> tuple[str, str]:
    """A new opt-out link for this try, in a savepoint (N6). With no forms
    host the mint raises ``RuntimeError`` and the savepoint keeps nothing."""
    async with db.begin_nested():
        return await mail_suppression.mint_optout_link(db, org, address)


async def _prepare(org: str) -> _Ready | _Done | None:
    """Claim one due row of *org* and check it, in ONE transaction that
    commits before any provider call. None when no row is due."""
    async with tenant_session(org) as db:
        row = await form_mail.claim_due(db, org)
        if row is None:
            return None
        got = await _checks(db, org, row)
        if isinstance(got, _Ready):
            return got
        status, code = got
        if status == "queued":
            await form_mail.hold(db, org, str(row.id), int(row.attempts), code)
        else:
            await form_mail.finish(db, org, str(row.id), "failed", code)
        return _Done(row_id=str(row.id), status=status, code=code)


async def _hold(org: str, ready: _Ready, code: str) -> None:
    async with tenant_session(org) as db:
        await form_mail.hold(db, org, ready.row_id, ready.attempts, code)


async def _finish(org: str, row_id: str, status: str, code: str | None) -> None:
    async with tenant_session(org) as db:
        ended = await form_mail.finish(db, org, row_id, status, code)
    if ended:
        _audit(org, row_id, status, code)


async def _owner_ok(org: str, ready: _Ready) -> str | None:
    """None when the owner may send now, else the code of a pause or an end
    (N5). The member logic is ``send_later._member``, imported, never copied."""
    from gateway.routes.email.automation import send_later

    try:
        member = await send_later._member(ready.owner, org)
    except send_later._ReadFailed:
        return PAUSE_READ_FAILED
    return END_OWNER_INACTIVE if isinstance(member, str) else None


async def _send(org: str, ready: _Ready) -> str:
    """Send one checked mail. Returns ``sent``, or the code of the outcome."""
    from gateway.routes.email.transport.send import (
        PlainSendNotStarted,
        send_plain_as_owner,
    )

    why = await _owner_ok(org, ready)
    if why == PAUSE_READ_FAILED:
        await _hold(org, ready, why)
        return why
    if why is not None:
        await _finish(org, ready.row_id, "failed", why)
        return why
    if not flags.forms_mail_allowed(org):
        # The owner flipped the flag off during the tick. Nothing goes.
        await _hold(org, ready, PAUSE_MAIL_OFF)
        return PAUSE_MAIL_OFF
    try:
        # No session is open here (EM-T4a-4 slice 4a). The helper opens its own
        # for the bound tenant, and ``run_tick`` binds *org*.
        await send_plain_as_owner(ready.owner, ready.account_id, ready.to,
                                  ready.subject, ready.body)
    except PlainSendNotStarted as exc:
        await _hold(org, ready, exc.code)
        return exc.code
    except Exception as exc:
        _log.warning("crm.form_mail.send_unknown", row_id=ready.row_id,
                     error=type(exc).__name__)
        await _finish(org, ready.row_id, "failed", END_SEND_UNKNOWN)
        return END_SEND_UNKNOWN
    await _finish(org, ready.row_id, "sent", None)
    return "sent"


async def _run_org(org: str) -> int:
    """One org in one tick. Returns the count of mails sent."""
    if not flags.forms_mail_allowed(org):
        return 0
    await _sweep(org)
    if await _mirror(org):
        return 0
    sent = 0
    for _ in range(BATCH):
        if _stopping.is_set() or not flags.forms_mail_allowed(org):
            break
        got = await _prepare(org)
        if got is None:
            break
        if isinstance(got, _Done):
            if got.status == "failed":
                _audit(org, got.row_id, "failed", got.code)
            _log.info("crm.form_mail.checked", row_id=got.row_id, status=got.status,
                      code=got.code)
            continue
        outcome = await _send(org, got)
        _log.info("crm.form_mail.tried", row_id=got.row_id, outcome=outcome)
        if outcome == "sent":
            sent += 1
    return sent


async def run_tick() -> dict[str, int]:
    """One pass over every org. It checks the flag first, so a tick sends
    nothing while ``CRM_FORMS_MAIL_ORGS`` does not hold the org. Never raises."""
    if not _any_org_listed():
        return {}
    sent: dict[str, int] = {}
    for org in await _orgs():
        if _stopping.is_set():
            break
        if not flags.forms_mail_allowed(org):
            continue
        token = bind_tenant(org)
        try:
            n = await _run_org(org)
            if n:
                sent[org] = n
        except Exception as exc:
            _log.warning("crm.form_mail.org_failed", error=type(exc).__name__)
        finally:
            release_tenant(token)
    return sent


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _log.warning("crm.form_mail.loop_error", error=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=TICK_SECONDS)


async def start_form_mail_loop() -> bool:
    """Start the job. It starts with no condition (N1). The flag gate is in
    :func:`run_tick`. Idempotent."""
    global _task
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="crm-form-mail")
    _log.info("crm.form_mail.loop_started", tick_secs=TICK_SECONDS)
    return True


async def stop_form_mail_loop() -> None:
    """Stop the job and wait for a tick in progress. Safe when it never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


__all__ = [
    "BATCH",
    "TICK_SECONDS",
    "run_tick",
    "start_form_mail_loop",
    "stop_form_mail_loop",
]
