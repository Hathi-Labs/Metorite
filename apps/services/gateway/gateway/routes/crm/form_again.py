"""CRM · run a failed form answer again (CRM-M10-UX-1b2, task 5568).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-1b2". No migration.

    POST /crm/forms/{form_id}/submissions/{submission_id}/retry

**The gates, in order.** The CRM router (404, 403), ``CRM_FORMS_ORGS`` (404),
``CRM_FORM_RETRY_ORGS`` (404), a CRM admin (403 ``not_crm_admin``), a Mirror org
(409 ``mirror_mode_create``), a deleted form or an answer of another form (404),
an answer that is not failed (409 ``not_failed``).

**One try, here, and no job.** The route runs the write itself, through
``public_form.retry_one``, in the one session of the request. So it works with
``JOB_QUEUE`` off, where a failed answer had no way to run again, and it needs
no column for the time of the press. A job is for a try that no person waits
for. This one has a person, and the person reads the result at once.

**Never two leads.** The route takes the locks of the door and of the job, in
their order: the mode of the org, the form, the submission. It reads the
outcome under those locks. So of two presses at one time, the second waits and
then reads the outcome of the first. An answer that a job still tries is
``retrying``, and the route refuses it. A job that comes late finds no
``retrying`` row and writes nothing.

**The answer.** ``{id, outcome, record}``. An outcome ``failed`` means that the
write failed again, and the row stays ``failed``. After the commit, the route
emits ``crm.form.submitted`` as the job does. The log holds ids and the outcome.

Fences: ``tests/unit/test_crm_form_again.py`` and
``tests/unit/test_crm_form_again_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends
from gateway import core_events
from gateway.routes.crm import flags, public_form
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from gateway.routes.crm.forms import (
    _form_id,
    _load,
    _not_found,
    _refuse_mirror,
    _refused,
    _require_admin,
)

_log = get_logger("gateway.crm.form_again")

_GATE = [Depends(flags.require_crm_forms), Depends(flags.require_form_retry)]
NOT_FAILED_TEXT = "This answer did not fail, or it is being tried now. Look at it again."


@router.post("/forms/{form_id}/submissions/{submission_id}/retry", dependencies=_GATE)
async def retry_submission(form_id: str, submission_id: str,
                           user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Run one failed answer again. A CRM admin only."""
    _require_admin(user)
    fid, sid = _form_id(form_id), _form_id(submission_id)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        org = str(current_tenant())
        await _load(db, fid, lock=True)
        tried = await public_form.retry_one(db, org, sid, last=True, by_hand_of=fid)
        if tried.state == "gone":
            raise _not_found()
        if tried.state == "not_failed":
            raise _refused("not_failed", NOT_FAILED_TEXT, status=409)
    made, form = tried.made, tried.form
    if made is None or form is None:
        _log.info("crm.forms.tried_again", form_id=fid, outcome="failed")
        return {"id": sid, "outcome": "failed", "record": None}
    _log.info("crm.forms.tried_again", form_id=fid, outcome=made.outcome)
    if not tried.day_old:  # an event says "now", and an old answer is not now
        await core_events.emit_form_submitted(
            org, fid, str(form.target), made.record_kind, made.record_id, made.outcome, tried.tag,
            made.new)
    return {"id": sid, "outcome": made.outcome,
            "record": ({"kind": made.record_kind, "id": str(made.record_id)}
                       if made.record_id else None)}


__all__ = ["NOT_FAILED_TEXT", "retry_submission"]
