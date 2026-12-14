"""CRM · the previews of a web form (CRM-FORMS S3 and WF-1a, tasks 4937 and 5891).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"S3 build notes" ("Page and preview") and the "WF-1a and UX-6 build notes".

    GET    /crm/forms/{form_id}/preview   text/html of a saved form (S3)
    POST   /crm/forms/preview             text/html of edits that are not saved

Both draw the page of ``form_page.render_form`` with submit off, so a preview
is the page. Both have the gates of each read of ``routes/crm/forms.py``, the
same CSP with ``sandbox``, and no script.

**The preview of unsaved edits.** The body has the keys of ``forms.FormIn``. A
draft may be incomplete, so :func:`draft_page` draws each part that is valid
and leaves out the others. It is a POST because a form does not fit in a URL.
⚠️ It is a READ. It stores nothing, so a Mirror org may call it, and no
version, history or bell row comes from it.

**The landing page** (WF-4, task 5900). Both previews draw it where the org is
on ``CRM_FORM_LANDING_ORGS`` (``form_landing.shown``).

**Tenancy (R5).** The org is the bound session of the request. The body names
no org. This module runs no SQL of its own.

Fences: ``tests/unit/test_crm_form_design.py`` and ``tests/unit/test_crm_forms_r8.py``
(R8, ``TestTheDesign``).
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from gateway.routes.crm import (
    flags,
    form_consent,
    form_design,
    form_landing,
    form_page,
    form_pictures,
)
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from gateway.routes.crm.forms import (
    FIELDS_MAX,
    FormFieldIn,
    _form_id,
    _json,
    _load,
    _read_json,
    draft_of,
    stored_field,
)
from pydantic import ValidationError
from starlette.responses import Response

#: The ``{contact}`` of the preview of a form with no ``privacy_contact``.
#: Only a member sees the preview. A visitor sees no form until it has one.
PREVIEW_NO_CONTACT = "(add a privacy contact)"

_GATE = [Depends(flags.require_crm_forms)]


def draft_fields(raw: Any) -> list[dict[str, Any]]:
    """The fields of a draft that a page can draw. A field that is not valid
    is left out. A field with no label yet says so."""
    out: list[dict[str, Any]] = []
    for item in raw[:FIELDS_MAX] if isinstance(raw, list) else []:
        try:
            field = stored_field(FormFieldIn.model_validate(item))
        except ValidationError:
            continue
        out.append({**field, "label": str(field["label"]).strip() or "Untitled field"})
    return out


def draft_page(raw: dict[str, Any], org_name: str, nonce: str,
               logo: form_design.Logo | None = None, org: str | None = None,
               pictures: Mapping[str, form_pictures.Picture] | None = None,
               picture: form_pictures.Picture | None = None) -> bytes:
    """The preview of a form that is not saved. *raw* is the body of the
    member, with the keys of ``forms.FormIn``. Each part that is valid shows.
    *org* is the bound tenant, which the flag of a landing page reads, and
    *pictures* are the pictures of the page. *picture* is the one of the look."""
    name = raw.get("name")
    contact = raw.get("privacy_contact")
    # A letter that UTF-8 has not becomes "?", as the page does it.
    contact = (contact.strip().encode("utf-8", "replace").decode()
               if isinstance(contact, str) else "")
    return _preview_page(
        name.strip()[:80] if isinstance(name, str) and name.strip() else "Untitled form",
        draft_fields(raw.get("fields")), raw.get("show_marketing_box", True) is True,
        contact if form_consent.is_email(contact) else "", org_name, nonce,
        form_design.design_of(raw.get("design")), logo,
        _landing(form_landing.shown(raw.get("landing"), org), org_name, pictures), picture)


def _landing(landing: dict[str, Any] | None, org_name: str,
             pictures: Mapping[str, form_pictures.Picture] | None) -> form_landing.Page | None:
    return form_landing.Page(landing, org_name, pictures or {}) if landing else None


def _preview_page(name: str, fields: list[dict[str, Any]], show_box: bool, contact: str,
                  org_name: str, nonce: str, design: dict[str, Any],
                  logo: form_design.Logo | None,
                  landing: form_landing.Page | None,
                  picture: form_pictures.Picture | None = None) -> bytes:
    """The page of a preview: the hosted page with submit off and no script."""
    wording = form_consent.render(org_name, contact or PREVIEW_NO_CONTACT)
    box = wording.box if form_consent.box_shows(fields, show_box) else None
    return form_page.render_form(name, fields, nonce, None, notice=wording.notice, box=box,
                                 design=design, logo=logo,
                                 landing=landing, picture=picture)


def _preview_answer(page: bytes, nonce: str, *, image: bool) -> Response:
    """The one answer of both previews: a page that shows only inside the
    product, with no script, and that no cache keeps. *image* is True for a page
    with a logo or a picture."""
    return HTMLResponse(page, headers={
        "Content-Security-Policy": form_page.page_csp(nonce, (), script=False, preview=True,
                                                      image=image),
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/forms/{form_id}/preview", dependencies=_GATE)
async def preview_form(form_id: str, user: UserContext = Depends(get_current_user)) -> Response:
    """The page of one form, as a visitor sees it, with submit off (S3). The
    renderer is the one of the hosted page. The page runs no script, and its
    CSP is a ``sandbox`` that shows only inside the product. A member with
    CRM access reads it, in any state. A form that keeps a draft (WF-3c) shows the
    draft, as the editor does."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        row = await _load(db, fid)
        org = current_tenant()
        if row.status in ("live", "paused") and flags.form_draft_allowed(org):
            row = SimpleNamespace(**{**row._mapping, **(await draft_of(db, fid)).values})
        name = await form_consent.org_name(db, org)
        design = form_design.design_of(getattr(row, "design", None))
        logo = await form_design.read_logo(db, org, name, design)
        landing = form_landing.shown(getattr(row, "landing", None), org)
        pictures = await form_pictures.read(db, org, landing)
        picture = await form_pictures.of_look(db, org, design) if landing is None else None
    nonce = secrets.token_urlsafe(16)
    page = _preview_page(row.name, list(_json(row.fields) or []), row.show_marketing_box,
                         str(row.privacy_contact or "").strip(), name, nonce, design, logo,
                         _landing(landing, name, pictures), picture)
    return _preview_answer(page, nonce, image=logo is not None or picture is not None
                           or bool(pictures))


@router.post("/forms/preview", dependencies=_GATE)
async def preview_draft(request: Request,
                        user: UserContext = Depends(get_current_user)) -> Response:
    """The page of a form that is not saved (WF-1a). The body has the keys of
    ``forms.FormIn``. It is the preview of a saved form in all else, and it
    stores nothing. A key that is not valid is left out, never refused."""
    raw = await _read_json(request)
    if not isinstance(raw, dict):
        raise RequestValidationError([{"type": "dict_type", "loc": ("body",),
                                       "msg": "The body is an object."}])
    async with _tenant_session() as db:
        org = current_tenant()
        name = await form_consent.org_name(db, org)
        design = form_design.design_of(raw.get("design"))
        logo = await form_design.read_logo(db, org, name, design)
        landing = form_landing.shown(raw.get("landing"), org)
        pictures = await form_pictures.read(db, org, landing)
        picture = await form_pictures.of_look(db, org, design) if landing is None else None
    nonce = secrets.token_urlsafe(16)
    return _preview_answer(draft_page(raw, name, nonce, logo, org, pictures, picture), nonce,
                           image=logo is not None or picture is not None or bool(pictures))


__all__ = ["PREVIEW_NO_CONTACT", "draft_fields", "draft_page", "preview_draft", "preview_form"]
