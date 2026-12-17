"""CRM · the codes, the links and the QR images of a web form (CRM-FORMS S6).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
route table and the "S6 build notes", which win where they differ. Task 4939,
epic 4933. No migration.

    GET /crm/forms/{form_id}/embed    {hosted_url, script_snippet, iframe_snippet,
                                       links:[{tag,url}], qr:[{tag,svg_url}]}
    GET /crm/forms/{form_id}/qr.svg   image/svg+xml (?tag=)

**The gates** are those of every read of ``routes/crm/forms.py``: the CRM
router (the kill switch, ``feature:crm``, the access rule), then
``flags.require_crm_forms`` (404 for an org off ``CRM_FORMS_ORGS``). The form
loads through ``forms._load`` in the one ``tenant_session``, so a form of
another org is 404 (R5). This module runs no SQL of its own.

**The states.** A ``live`` or a ``paused`` form answers with its STORED
token, so a paused form keeps its code. A ``draft`` is 409 ``form_not_live``.
A ``closed`` form is 409 ``form_closed``.

**A popup or a side tab** (WF-3e, task 6094). An org on ``CRM_FORM_KIT_ORGS``
also gets ``popup_snippet`` and ``tab_snippet``. Each one is the script code with
``data-show``, the words and the two colours of the button. The flag stops the
codes only: a code that stands on a website works after a flip back.

**The base** is ``brand.forms_base_url()``. When it is empty, both routes
give 503 ``forms_host_missing``. A link is never relative.

**The codes.** The script code is ``<script src="{base}/f/embed.js"
data-form="{token}" async></script>``. The iframe code has a fixed height,
because no script sizes it. The server escapes each attribute value with
``form_page.esc``. The browser builds no code (S9 rule).

**The QR image** is an SVG from ``segno``. It holds paths only, with no
script and no link. The answer has ``nosniff`` and the CSP ``default-src
'none'``. A tag that the form does not hold is 422 ``unknown_tag``.

Fences: ``tests/unit/test_crm_form_embed.py`` and
``tests/unit/test_crm_ui_actions.py`` (the planned rows of S10).
"""

from __future__ import annotations

import io
from typing import Any
from urllib.parse import quote, urlencode

import segno
from acb_auth import UserContext, get_current_user
from acb_common import brand
from fastapi import Depends, HTTPException, Query
from gateway import form_targets
from gateway.routes.crm import flags, form_design, form_kit, form_layout, form_page
from gateway.routes.crm.core import _tenant_session, router
from gateway.routes.crm.forms import TAG_RE, _form_id, _json, _load, _refused
from starlette.responses import Response

#: The height of the plain iframe code of a form with no field. No script
#: sizes that frame, so :func:`iframe_height` adds each field. Too low hides
#: the button, and too high leaves a little space under it.
IFRAME_HEIGHT = 400
_FIELD_HEIGHT = 104
_FIELD_HEIGHTS: dict[str, int] = {"textarea": 184, "checkbox": 72, "rating": 152}
#: A choose-many question with no choice, and each of its choices (WF-3d).
_MANY_HEIGHT, _CHOICE_HEIGHT = 64, 46
#: The line "Question 2 of 5" with the second button, and the photo (WF-3e).
_STEPS_HEIGHT, _PICTURE_HEIGHT = 120, 280

#: The headers of a QR image.
QR_HEADERS: dict[str, str] = {
    "Content-Security-Policy": "default-src 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}

_GATE = [Depends(flags.require_crm_forms)]


def _base() -> str:
    """The forms base, or 503 ``forms_host_missing``. Never relative."""
    base = brand.forms_base_url().strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        raise HTTPException(status_code=503, detail={
            "code": "forms_host_missing",
            "message": "The forms address is not set on this server."})
    return base


def _open_row(row: Any) -> Any:
    """The form when it has a code: ``live`` or ``paused``. Else 409."""
    if row.status == "closed":
        raise _refused("form_closed", "This form is closed.", status=409)
    if row.status not in ("live", "paused") or not row.token:
        raise _refused("form_not_live", "This form is not live.", status=409)
    return row


def hosted_url(base: str, token: str) -> str:
    """The page of the form on the forms host."""
    return f"{base}/f/{quote(str(token), safe='')}"


def tagged(url: str, tag: str | None) -> str:
    """*url* with ``?tag=`` for a tag, or as it is."""
    return f"{url}?{urlencode({'tag': tag})}" if tag else url


def script_snippet(base: str, token: str) -> str:
    """The one line of the script embed. Each attribute value is escaped."""
    src = form_page.esc(f"{base}/f/embed.js")
    return f'<script src="{src}" data-form="{form_page.esc(token)}" async></script>'


#: The most letters of a headline that the button of a popup takes.
BUTTON_WORDS_MAX = 32
BUTTON_WORDS = "Open the form"


def popup_snippet(base: str, token: str, show: str, design: dict[str, Any], name: str) -> str:
    """:func:`script_snippet` for a button that opens the form in a dialog.
    *show* is ``popup`` or ``tab``. The words name the dialog too."""
    title = form_design.headline(design, name).strip()
    if not 0 < len(title) <= BUTTON_WORDS_MAX:
        title = design.get("button") or BUTTON_WORDS
    color = design.get("color")
    more = {"data-show": show, "data-title": title}
    if color:
        more |= {"data-color": color, "data-ink": form_design.ink_on(color)}
    words = "".join(f' {k}="{form_page.esc(v)}"' for k, v in more.items())
    return script_snippet(base, token).replace(" async>", f"{words} async>")


def iframe_height(row: Any, design: dict[str, Any]) -> int:
    """The height of the frame of one form, in pixels."""
    out = IFRAME_HEIGHT
    fields = _json(getattr(row, "fields", None)) or []
    # The height of each question. A form of steps shows one at a time (WF-3e).
    each = [0]
    for field in fields:
        kind = form_targets.form_type(str(field.get("type") or "text"))
        if kind == form_kit.CHOOSE_MANY:
            each.append(_MANY_HEIGHT + _CHOICE_HEIGHT * len(field.get("options") or []))
            continue
        each.append(_FIELD_HEIGHTS.get(kind, _FIELD_HEIGHT))
    out += max(each) + _STEPS_HEIGHT if form_layout.steps(design, fields) else sum(each)
    # The photo stands over the form in a narrow frame.
    out += _PICTURE_HEIGHT if form_design.picture_id(design) else 0
    out += 72 if getattr(row, "show_marketing_box", False) else 0
    out += 64 if design.get("intro") else 0
    out += 80 if design.get("logo") else 0
    return min(out, 4000)


def iframe_snippet(url: str, name: str, height: int = IFRAME_HEIGHT) -> str:
    """The plain iframe code. ``embed=1`` gives the page
    with no card, so it fits the website."""
    return (f'<iframe src="{form_page.esc(url + "?embed=1")}" title="{form_page.esc(name)}" '
            f'width="100%" height="{height}" style="border:0" loading="lazy"></iframe>')


def qr_path(form_id: str, tag: str | None) -> str:
    """The member route of the QR image of one tag."""
    return tagged(f"/crm/forms/{form_id}/qr.svg", tag)


def embed_out(row: Any, base: str, *, popups: bool = False) -> dict[str, Any]:
    """The answer of ``GET /crm/forms/{id}/embed`` for an open form. *popups* adds
    the codes of WF-3e."""
    url = hosted_url(base, row.token)
    tags: list[str | None] = [None, *[t for t in (row.source_tags or []) if t]]
    design = form_design.design_of(getattr(row, "design", None))
    title = form_design.headline(design, row.name)
    return {
        "hosted_url": url,
        "script_snippet": script_snippet(base, row.token),
        # A visitor reads the title, so it is the headline (WF-1a).
        "iframe_snippet": iframe_snippet(url, title, iframe_height(row, design)),
        **({f"{show}_snippet": popup_snippet(base, row.token, show, design, row.name)
            for show in ("popup", "tab")} if popups else {}),
        "links": [{"tag": t, "url": tagged(url, t)} for t in tags],
        "qr": [{"tag": t, "svg_url": qr_path(str(row.id), t)} for t in tags],
    }


def qr_svg(data: str) -> bytes:
    """An SVG of the QR code of *data*: dark paths on a white field."""
    buf = io.BytesIO()
    segno.make(data, error="m").save(
        buf, kind="svg", scale=8, border=4, dark="#000", light="#fff",
        xmldecl=False, svgclass=None, lineclass=None)
    return buf.getvalue()


@router.get("/forms/{form_id}/embed", dependencies=_GATE)
async def form_embed(form_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The codes, the links and the QR addresses of a live or paused form."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        row = _open_row(await _load(db, fid))
    return embed_out(row, _base(), popups=flags.form_kit_allowed(user.organization_id))


@router.get("/forms/{form_id}/qr.svg", dependencies=_GATE)
async def form_qr(
    form_id: str,
    tag: str | None = Query(default=None, max_length=64),
    user: UserContext = Depends(get_current_user),
) -> Response:
    """The QR image of the link of one tag, or of the link with no tag."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        row = _open_row(await _load(db, fid))
    wanted = (tag or "").strip() or None
    if wanted is not None and (not TAG_RE.match(wanted) or wanted not in list(row.source_tags or [])):
        raise _refused("unknown_tag", "This form has no such source tag.")
    url = tagged(hosted_url(_base(), row.token), wanted)
    return Response(qr_svg(url), media_type="image/svg+xml", headers=dict(QR_HEADERS))


__all__ = [
    "IFRAME_HEIGHT",
    "embed_out",
    "form_embed",
    "form_qr",
    "hosted_url",
    "iframe_height",
    "iframe_snippet",
    "popup_snippet",
    "qr_svg",
    "script_snippet",
]
