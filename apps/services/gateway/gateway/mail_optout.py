"""The opt-out door: the surface of the door kind ``mail_optout`` (CRM-FORMS S13a).

Spec: ``project-docs/specs/crm_conversational.md`` "S13 build notes" B6 and
B7, and CRM-M11 item 4. Task 5348.

* ``GET /f/<token>?u=<u>`` shows a plain page with one button. It changes
  nothing, because a mail scanner follows each link in a mail.
* ``POST /f/<token>/submit?u=<u>`` puts the address of the link on the list
  of the org at once (``mail_suppression.suppress_by_link``), and shows a
  plain done page. The body may be any shape (a form post, an RFC 8058
  one-click post, or empty). The handler never reads it.

**No oracle.** A known ``u``, an unknown ``u``, a bad shape and no ``u`` give
the same page with the same status. Only the action of the form carries the
``u`` of the request back, and only when it has the shape of a link.

**The flags.** The kind is in ``public_door.FLAG_EXEMPT_KINDS``, so the door
skips ``PUBLIC_DOOR_ORGS`` for it (B7). This handler reads no ``CRM_FORMS_*``
flag. So a link in a sent mail works when the forms are off. The size cap,
the Origin rule and the rate limit of the door still apply.

**The page.** No script, no style sheet, no image and no frame. It names no
org and no address. ``Referrer-Policy: no-referrer`` keeps ``u`` out of any
other request. The form posts only to this host (``form-action 'self'``).
"""

from __future__ import annotations

from html import escape

from fastapi.responses import HTMLResponse
from starlette.responses import Response

from gateway import mail_suppression, public_door

DOOR_KIND = mail_suppression.DOOR_KIND

#: The CSP of both pages: they load nothing and run nothing, and the form
#: posts only to this host.
PAGE_CSP = ("default-src 'none'; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'")

ASK_TEXT = "Do you want to stop these emails?"
BUTTON_TEXT = "Stop these emails"
DONE_TEXT = "You will not get these emails again."

_HEAD = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<meta name="robots" content="noindex">'
    "<title>Email preferences</title></head><body>"
)


def _page(body: str) -> Response:
    return HTMLResponse((_HEAD + body + "</body></html>").encode("utf-8"), status_code=200,
                        headers={"Content-Security-Policy": PAGE_CSP,
                                 "Referrer-Policy": "no-referrer"})


def ask_page(path: str, u: object) -> Response:
    """The page of a link: one button that posts to the door."""
    action = path.rstrip("/") + "/submit"
    if isinstance(u, str) and mail_suppression.U_RE.match(u):
        action += "?u=" + u
    return _page(f"<p>{escape(ASK_TEXT)}</p>"
                 f'<form method="post" action="{escape(action, quote=True)}">'
                 f'<button type="submit">{escape(BUTTON_TEXT)}</button></form>')


def done_page() -> Response:
    """The page after the post. The same for every ``u``."""
    return _page(f"<p>{escape(DONE_TEXT)}</p>")


class OptoutSurface:
    """The handler of the door kind ``mail_optout``."""

    async def view(self, req: public_door.DoorRequest) -> Response:
        if req.door.ref_id != req.door.organization_id:
            return public_door.not_found(public_door.VIEW)
        return ask_page(req.path, req.query.get("u"))

    async def submit(self, req: public_door.DoorRequest) -> Response:
        if req.door.ref_id != req.door.organization_id:
            return public_door.not_found(public_door.SUBMIT)
        await mail_suppression.suppress_by_link(
            req.db, req.door.organization_id, req.query.get("u"))
        return done_page()


SURFACE = OptoutSurface()


def register() -> None:
    """Register the surface of ``mail_optout`` once. A second call does nothing."""
    if public_door.surface_for(DOOR_KIND) is None:
        public_door.register_surface(DOOR_KIND, SURFACE)


register()


__all__ = ["DOOR_KIND", "SURFACE", "OptoutSurface", "ask_page", "done_page", "register"]
