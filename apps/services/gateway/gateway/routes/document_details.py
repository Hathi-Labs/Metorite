"""The admin routes of the company details for documents (OI-6a, task 7092).

Spec: ``project-docs/specs/organization_identity.md`` §4a. The store and each
rule of a field are ``gateway/document_details.py``.

    GET  /settings/document-details    the details, and the choices of the form
    PUT  /settings/document-details    replace the details

Each handler checks in this order:

1. ``details_allowed`` for the org of the session, else 404. No session opens
   and no body is read, so an org off the flag learns nothing.
2. :data:`ADMIN_RIGHT`, else 403.
3. ``PUT`` only: the organization of the form (:data:`EXPECTED_ORG`). One that is
   missing, or is not the org of the session, is 409 ``other_organization``. The
   answer holds no details, and no body is read. ⚠️ The header only refuses. It
   never chooses the org of a read or of a write (R5).
4. ``PUT`` only: the ``If-Match`` header (400 for a bad token). Then the body,
   read with a cap (413), then its shape and its fields (422). The 422 lists
   each bad field at once, by its path, so the form can mark each one.
5. One ``tenant_session()``. A token that is not the stored time is 412
   ``precondition_failed``, and nothing is written. **No header means "I saw no
   saved details"**, so it is 412 too when a row exists.

⚠️ The details hold a bank account. No log line and no audit line here holds a
value. A fault logs ``type(exc).__name__`` only, because the text of a
SQLAlchemy error holds the bound JSON. One write makes ONE audit event, after
the commit, with the names of the changed fields. A read fault is 503, and never
an empty form.

The org and the admin come from the session, never from the request (R5). No
route here answers a member who is not an admin.
"""

from __future__ import annotations

import json
from typing import Any, NoReturn

from acb_audit import AuditEvent, record
from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from gateway import document_details as store
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects.core import parse_precondition

_log = get_logger("gateway.routes.document_details")

router = APIRouter(prefix="/settings", tags=["settings"])

#: The right of an admin over the settings of the org.
ADMIN_RIGHT = "admin:settings:manage"

#: The largest legal document fits (a test holds that), and a larger body stops.
MAX_BODY_BYTES = 128 * 1024

#: The organization that the page read its form from. ``GET`` gives it as
#: ``organization_id``.
EXPECTED_ORG = "X-Expected-Organization"

NO_ADMIN_RIGHT = "Only an admin of your organization can open the company details."
BAD_BODY_TEXT = "The form sent something that we cannot read. Load the page again."
TOO_LARGE_TEXT = "The details are too long. Make the texts shorter, then save again."
UNREADABLE_TEXT = "We cannot read the company details now. Try again in a few seconds."
NOT_SAVED_TEXT = "We could not save the company details. Try again in a few seconds."
OTHER_ORG_TEXT = ("Your account changed since you opened this page, so nothing was saved. "
                  "Load the page again.")
STALE_TEXT = "Someone else changed the company details since you opened this page."


def _refused(status: int, code: str, message: str, **more: Any) -> HTTPException:
    return HTTPException(status_code=status,
                         detail={"code": code, "message": message, **more})


def _admin_gate(user: UserContext) -> None:
    """404 for an org off the flag, then 403 without the right. The flag comes
    first, so an org off it learns nothing from a 403."""
    if not store.details_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")
    if not user.has_permission(ADMIN_RIGHT):
        raise _refused(403, "forbidden", NO_ADMIN_RIGHT)


def _same_org_gate(user: UserContext, expected: str | None) -> None:
    """409 when the form names no org, or another org than the session."""
    own = str(user.organization_id or "").strip().lower()
    # A direct call (a test) gets the Header sentinel, so only a str counts.
    named = expected.strip().lower() if isinstance(expected, str) else ""
    if not named or named != own:
        raise _refused(409, "other_organization", OTHER_ORG_TEXT)


def _answer(details: store.Details) -> dict[str, Any]:
    return {"details": details.doc, "updated_by": details.updated_by,
            "updated_at": details.updated_at}


async def _read_body(request: Request) -> bytes:
    """The bytes of the body. The read stops past :data:`MAX_BODY_BYTES`."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise _refused(413, "body_too_large", TOO_LARGE_TEXT)
        chunks.append(chunk)
    return b"".join(chunks)


def _doc(raw: bytes) -> dict[str, Any]:
    """The checked document of the body. A 422 never repeats a value."""
    try:
        return store.clean_doc(json.loads(raw))
    except store.DetailsInvalid as exc:
        raise _refused(422, "bad_fields", "Some details need a correction.",
                       errors=[p.as_dict() for p in exc.problems]) from None
    except (ValueError, RecursionError):  # not JSON, or another shape
        raise _refused(422, "bad_body", BAD_BODY_TEXT) from None


def _fault(event: str, exc: Exception, code: str, words: str) -> NoReturn:
    """503 for a fault. ⚠️ Only the NAME of the error goes in the log."""
    _log.warning(event, error=type(exc).__name__)
    raise _refused(503, code, words) from None


@router.get("/document-details")
async def get_document_details(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The company details of the org, for an admin. A fault is 503."""
    _admin_gate(user)
    try:
        async with _tenant_session() as db:
            details = await store.read_details(db)
    except Exception as exc:
        _fault("document_details.read_failed", exc, "details_unreadable", UNREADABLE_TEXT)
    return {**_answer(details), "organization_id": str(user.organization_id),
            "choices": store.form_choices()}


@router.put("/document-details")
async def put_document_details(
    request: Request,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
    expected_org: str | None = Header(None, alias=EXPECTED_ORG),
) -> dict[str, Any]:
    """Replace the company details. Only an admin may."""
    _admin_gate(user)
    _same_org_gate(user, expected_org)
    # A direct call (a test) gets the Header sentinel, so only a str counts.
    expected = parse_precondition(if_match) if isinstance(if_match, str) else None
    doc = _doc(await _read_body(request))
    who = str(user.email or "").strip().lower()
    try:
        async with _tenant_session() as db:
            saved = await store.save_details(db, doc=doc, by=who, if_match=expected)
    except store.DetailsStale as exc:
        raise _refused(412, "precondition_failed", STALE_TEXT,
                       current=_answer(exc.current)) from None
    except Exception as exc:
        _fault("document_details.write_failed", exc, "details_not_saved", NOT_SAVED_TEXT)
    if saved.written:
        record(AuditEvent(
            actor=f"user:{who}",
            action="org.document_details.update",
            target=f"org_settings:{store.SETTING_KEY}",
            payload={"by": who, "fields": list(saved.fields)},
            organization_id=str(user.organization_id),
        ))
    return {**_answer(saved.details), "changed": saved.written}
