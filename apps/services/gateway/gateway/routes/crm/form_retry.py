"""CRM · the retry of a failed form write (CRM-FORMS UX-1b, task 5557).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-1b build notes"
under CRM-M10. The producer is ``public_form._queue_retry``, at the door. The
SQL of a try is ``public_form.retry_one``, so this module runs no SQL on
``crm_forms`` or ``crm_form_submissions``.

**The kind.** ``crm.form_retry`` is a ``detached`` kind with
``idempotent=True``, ``effect="write"`` and :data:`POLICY`. It calls no
provider. It needs the detached mode for ``claim.attempts``, because the last
try writes ``failed``. A second try is safe: each try runs under ``hold`` and
acts only on a ``retrying`` row.

**One try** (:func:`retry`). One ``tenant_session(org)``, with *org* bound
for the try. The org comes from the worker, never from the payload. In it,
in this order:

1. ``queue.hold``. False means another claim took the job, so the try writes
   nothing.
2. ``public_form.retry_one``: the form lock, the submission lock, the write.
3. ``again`` raises :class:`RetryFailed` with ``create_failed``. The session
   rolls back, and the queue takes the next try with its own backoff.
4. Else ``queue.complete``. The record, the outcome, the mail row and
   ``done`` commit together.
5. After the commit, ``core_events.emit_form_submitted`` once, for a ``done``
   try.

**No answer leaves the database.** The payload holds the submission id only.
Any other error of a try becomes :class:`RetryFailed` with the error class
only, because the text of a SQL error can hold a bound answer. The worker
writes that text to ``jobs.last_error``.

Dark: the door queues a job only while ``JOB_QUEUE`` is on, and the try
writes a record only for an org on ``CRM_FORMS_ORGS``.

Fences: ``tests/unit/test_crm_public_form_retry_r8.py`` (R8) and
``tests/unit/test_job_effects_fence.py``.
"""

from __future__ import annotations

import uuid
from typing import Any

from acb_common import get_logger
from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway import core_events
from gateway.jobs import queue, worker
from gateway.routes.crm import public_form

_log = get_logger("gateway.crm.form_retry")

KIND = public_form.RETRY_KIND
#: What the kind may do (BR-7a).
POLICY = (
    "UX-1b: finds or makes the CRM lead, deal or module record of ONE stored form submission, "
    "through the form target's create, as the door does. Only an org on "
    "CRM_FORMS_ORGS in Native mode, for a submission under 1 hour old. Acts "
    "only on a retrying row, under the form lock. Never more than one record"
)


class RetryFailed(Exception):
    """A try that failed. Its text is a fixed reason or an error class, never
    the text of an error, so ``jobs.last_error`` holds no answer."""


class _Lost(Exception):
    """``complete`` changed no row after ``hold`` passed. The raise rolls the
    try back."""


def _submission_id(payload: dict[str, Any]) -> str | None:
    raw = payload.get("submission_id") if isinstance(payload, dict) else None
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        return None


async def retry(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`KIND`. See the module docstring."""
    submission_id = _submission_id(payload)
    if submission_id is None:
        async with tenant_session(org) as db:
            await queue.give_up(db, claim, "BadPayload: no submission id", now=worker._now())
        return
    last = claim.attempts >= claim.max_attempts
    # `core.insert_row` reads the Mirror guard of the BOUND org. The worker's
    # `run_org` binds it already. Bind it here too, so the try never depends
    # on its caller. The org is the org of the job row.
    token = bind_tenant(str(org))
    try:
        async with tenant_session(org) as db:
            if not await queue.hold(db, claim):
                _log.info("crm.form_retry.lost", job_id=claim.id)
                return
            result = await public_form.retry_one(db, org, submission_id, last=last)
            if result.state == "again":
                raise RetryFailed("create_failed")
            if await queue.complete(db, claim, now=worker._now()) != 1:
                raise _Lost(claim.id)
    except RetryFailed:
        raise
    except _Lost:
        _log.warning("crm.form_retry.complete_lost", job_id=claim.id)
        return
    except Exception as exc:
        # The text of a SQL error can hold a bound answer. Keep the class only.
        raise RetryFailed(type(exc).__name__) from None
    finally:
        release_tenant(token)
    made, form = result.made, result.form
    if result.state == "done" and made is not None and form is not None:
        await core_events.emit_form_submitted(
            str(org), str(form.id), str(form.target), made.record_kind, made.record_id,
            made.outcome, result.tag, made.new)


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind. *replace* serves a test that empties the registry."""
    worker.register(KIND, retry, mode="detached", idempotent=True, replace=replace,
                    effect="write", policy=POLICY)


register_jobs()


__all__ = ["KIND", "POLICY", "RetryFailed", "register_jobs", "retry"]
