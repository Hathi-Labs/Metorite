"""CRM · the delete of one form submission (CRM-M10-UX-7b, task 5017, FX-54).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "UX-7 build
notes", part UX-7b, and the owner answers D1 and D5 of task 5017. No
migration.

    DELETE /crm/forms/{form_id}/submissions/{submission_id}    204

**Who.** The route dependency ``flags.require_crm_forms`` gives 404 to an
org off ``CRM_FORMS_ORGS``. Then only a CRM admin (``admin:access:manage``)
deletes, else 403 ``not_crm_admin`` (D5). A form that is not in the org, a
deleted form, or a submission that is not of that form is 404. So a second
org gets 404 and loses nothing.

**What goes, in one transaction** (D1). The form row is read ``FOR UPDATE``
and then the submission row ``FOR UPDATE``. That is the lock order of the
door and of the retry job. Then, in this order, because each key to the
submission is ON DELETE NO ACTION:

1. The mail row of the submission, in any status
   (``form_mail.delete_for_submission``, the one module of that queue).
2. Each consent row of the submission (``crm_consents``).
3. The submission row, with its answers, its retry key and its address hash.
4. One Change history row: the area ``form``, ``entity_id`` the form id, the
   action ``delete``, the ladder ``always_ask`` and ``reversible`` false.
   ``before`` holds the submission id, its time, its outcome, its record and
   the two counts. It holds no answer and no visitor value.

A failure at any step rolls back all four.

**What stays.** The lead, the deal, the contact, their notes and tasks, and
their own history rows. The form and ``submissions_total``, which counts
posts and holds no personal data. The ``jobs`` row of a retry, which holds the
submission id only: its next try finds no row and writes nothing. The opt-out
link of a sent mail, which holds a hash only, so the person can still opt out.

**The Mirror mode.** The delete runs in Mirror mode too. It touches no
record and no table of the sync, and an admin must be able to delete personal
data in each mode.

**Tenancy (R5).** The org is the bound session of the request, never a body
key or a query value. Each statement runs in the one ``tenant_session`` and
names the org too.

Fences: ``tests/unit/test_crm_forms_erasure_r8.py`` (R8, two orgs),
``tests/unit/test_crm_consent.py`` (the writers of ``crm_consents``) and
``tests/unit/test_crm_change_history.py`` (the logged routes).
"""

from __future__ import annotations

import uuid
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request
from gateway.routes.crm import change_log, flags, form_mail, forms
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from sqlalchemy import text
from starlette.responses import Response

_log = get_logger("gateway.crm.form_erase")

#: The text of a 404 for a submission that is not there.
NOT_FOUND_TEXT = "Submission not found"

#: The submission of one form, locked for the delete. No answer is read.
_SUBMISSION_SQL = (
    "SELECT id, created_at, outcome, record_kind, record_id FROM crm_form_submissions "
    "WHERE organization_id = CAST(:o AS uuid) AND form_id = CAST(:f AS uuid) "
    "AND id = CAST(:s AS uuid) FOR UPDATE"
)

#: Each consent row of one submission (D1). B2 of the S4 build notes names
#: this module as the one that deletes a consent row, besides the org purge.
_DELETE_CONSENTS_SQL = (
    "DELETE FROM crm_consents WHERE organization_id = CAST(:o AS uuid) "
    "AND submission_id = CAST(:s AS uuid)"
)

_DELETE_SUBMISSION_SQL = (
    "DELETE FROM crm_form_submissions WHERE organization_id = CAST(:o AS uuid) "
    "AND id = CAST(:s AS uuid)"
)


def _submission_id(raw: str) -> str:
    try:
        return str(uuid.UUID(raw))
    except (ValueError, TypeError):
        raise HTTPException(status_code=404, detail=NOT_FOUND_TEXT) from None


def history_before(row: Any, *, consents: int, mails: int) -> dict[str, Any]:
    """The ``before`` of the history row. No answer, no page, no tag and no
    address hash: only ids, the time, the outcome and the counts."""
    return {
        "submission_id": str(row.id),
        "created_at": row.created_at.isoformat() if row.created_at is not None else None,
        "outcome": row.outcome,
        "record_kind": row.record_kind,
        "record_id": None if row.record_id is None else str(row.record_id),
        "consent_rows": consents,
        "mail_rows": mails,
    }


@router.delete("/forms/{form_id}/submissions/{submission_id}", status_code=204,
               dependencies=[Depends(flags.require_crm_forms)])
async def delete_submission(form_id: str, submission_id: str, request: Request,
                            user: UserContext = Depends(get_current_user)) -> Response:
    """Delete one submission of one form, with its consent rows and its mail
    row. The record that it made stays. Only a CRM admin. See the module
    docstring."""
    forms._require_admin(user)
    fid = forms._form_id(form_id)
    sid = _submission_id(submission_id)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        bound = current_tenant()
        if not bound:
            raise HTTPException(status_code=404, detail=NOT_FOUND_TEXT)
        org = str(bound)
        form = await forms._load(db, fid, lock=True)
        row = (await db.execute(text(_SUBMISSION_SQL), {"o": org, "f": fid, "s": sid})).first()
        if row is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND_TEXT)
        mails = await form_mail.delete_for_submission(db, org, sid)
        consents = int((await db.execute(text(_DELETE_CONSENTS_SQL),
                                         {"o": org, "s": sid})).rowcount or 0)
        await db.execute(text(_DELETE_SUBMISSION_SQL), {"o": org, "s": sid})
        await change_log.log_change(db, user, change_log.Change(
            area=forms.HISTORY_AREA, action=change_log.DELETE,
            summary=f"Deleted a submission of the form {change_log.quoted(form.name)}",
            ladder=change_log.ALWAYS_ASK, entity_id=fid,
            before=history_before(row, consents=consents, mails=mails), after=None,
            reversible=False,
        ), via=via)
    _log.info("crm.forms.submission_deleted", form_id=fid, submission_id=sid,
              consent_rows=consents, mail_rows=mails)
    return Response(status_code=204)


__all__ = ["NOT_FOUND_TEXT", "delete_submission", "history_before"]
