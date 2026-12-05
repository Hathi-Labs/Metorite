"""The opt-out door: the surface of the door kind ``mail_optout`` (CRM-FORMS S13a).

Spec: ``project-docs/specs/crm_conversational.md`` "S13 build notes" B6 and
B7, and CRM-M11 item 4. Task 5348.

* ``GET /f/<token>?u=<u>`` shows a plain page with one button. It changes
  nothing, because a mail scanner follows each link in a mail.
* ``POST /f/<token>/submit?u=<u>`` puts the address of the link on the list
  of the org at once (``mail_suppression.suppress_by_link``), and shows a
  plain done page. The body may be any shape (a form post, an RFC 8058
  one-click post, or empty). The handler never reads it.

**Honest pages.** The done page shows only when a link row was found and its
address is on the list now. A missing ``u``, a cut ``u`` (a bad shape) and a
well-shaped ``u`` that names no link show the page :data:`INCOMPLETE_TEXT`,
with the next step. GET shows that page for a bad shape too, and reads no
database for any ``u``. ``u`` is 256 random bits, so the difference between
a known and an unknown ``u`` tells a guesser nothing of use. The pages name
no org and no address.

**Errors.** :func:`error_page` is the page of this kind for a refusal of the
door (403 Origin, 429 limit, 503 Redis, 404 handler fault).
``public_door.serve`` calls it in place of the JSON answer, so a person never
sees raw JSON. It keeps the status and the ``Retry-After`` header.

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
INCOMPLETE_TEXT = "This link is not complete. Open the link in the email again."
BUSY_TEXT = "Too many tries. Wait one minute, then open the link in the email again."
ERROR_TEXT = "We could not do this now. Open the link in the email again later."

_HEAD = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<meta name="robots" content="noindex">'
    "<title>Email preferences</title></head><body>"
)


def _page(body: str, status: int = 200, headers: dict[str, str] | None = None) -> Response:
    return HTMLResponse((_HEAD + body + "</body></html>").encode("utf-8"), status_code=status,
                        headers={"Content-Security-Policy": PAGE_CSP,
                                 "Referrer-Policy": "no-referrer", **(headers or {})})


def _well_shaped(u: object) -> bool:
    return isinstance(u, str) and bool(mail_suppression.U_RE.match(u))


def ask_page(path: str, u: object) -> Response:
    """The page of a link: one button that posts to the door. A ``u`` with a
    bad shape, or no ``u``, gives :func:`incomplete_page`."""
    if not _well_shaped(u):
        return incomplete_page()
    action = path.rstrip("/") + "/submit?u=" + str(u)
    return _page(f"<p>{escape(ASK_TEXT)}</p>"
                 f'<form method="post" action="{escape(action, quote=True)}">'
                 f'<button type="submit">{escape(BUTTON_TEXT)}</button></form>')


def done_page() -> Response:
    """The page after a post that put the address on the list."""
    return _page(f"<p>{escape(DONE_TEXT)}</p>")


def incomplete_page() -> Response:
    """The page of a link that is cut, missing or unknown. It changes nothing
    and claims nothing."""
    return _page(f"<p>{escape(INCOMPLETE_TEXT)}</p>")


def error_page(status: int, code: str, headers: dict[str, str] | None = None) -> Response:
    """The page of a refusal of the door, with the same status. ``code`` is
    the JSON code that other kinds get. Static: no org and no database."""
    text = BUSY_TEXT if code == "rate_limited" else ERROR_TEXT
    return _page(f"<p>{escape(text)}</p>", status, headers)


class OptoutSurface:
    """The handler of the door kind ``mail_optout``."""

    def error_page(self, status: int, code: str,
                   headers: dict[str, str] | None = None) -> Response:
        """The page of a refusal of the door (``public_door.serve``)."""
        return error_page(status, code, headers)

    async def view(self, req: public_door.DoorRequest) -> Response:
        if req.door.ref_id != req.door.organization_id:
            return error_page(404, "not_found")
        return ask_page(req.path, req.query.get("u"))

    async def submit(self, req: public_door.DoorRequest) -> Response:
        if req.door.ref_id != req.door.organization_id:
            return error_page(404, "not_found")
        u = req.query.get("u")
        if not _well_shaped(u):
            return incomplete_page()
        if await mail_suppression.suppress_by_link(req.db, req.door.organization_id, u):
            return done_page()
        return incomplete_page()


SURFACE = OptoutSurface()


def register() -> None:
    """Register the surface of ``mail_optout`` once. A second call does nothing."""
    if public_door.surface_for(DOOR_KIND) is None:
        public_door.register_surface(DOOR_KIND, SURFACE)


register()


__all__ = ["DOOR_KIND", "SURFACE", "OptoutSurface", "ask_page", "done_page", "error_page",
           "incomplete_page", "register"]
