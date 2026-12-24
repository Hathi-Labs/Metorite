"""The preview of a mail body that the chat card shows (task 5536).

``POST /email/markdown/preview`` runs :func:`markdown_mail.mail_bodies`, the
converter of each Markdown send, and answers the two parts. So the card shows
the mail that the recipient gets, and the browser never renders Markdown by
its own rules. A Markdown editor in the browser (``marked``) reads ``__init__``
as bold and writes ``<`` as ``&lt;``, and the gateway does not: a preview of
the browser would show a mail that does not go out.

``held`` is true for the card of a held chat (a ``no_egress`` run, H-236). That
send goes as the text part alone (``held_card._act_new``, and the reply card
with ``held: true``), so the preview answers no HTML.

The route writes nothing and reads no table, so it reads no mailbox. It is a
member route behind the email feature gate of the router, never public. The
card draws the HTML through the client copy of the mail allowlist
(``cleanSignatureHtml``), as it draws a signature.
Fence: ``tests/unit/test_email_markdown_preview.py``.
"""
from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends
from gateway.routes.email.core import router
from gateway.routes.email.markdown_mail import mail_bodies
from pydantic import BaseModel, ConfigDict, Field

#: The longest body that the preview takes. It is twice ``MAX_REPLY_BODY``
#: (``acb_skills.reply_card``), so a card body always fits.
MAX_PREVIEW_BODY = 40_000


class MarkdownPreviewRequest(BaseModel):
    """One body, as the card holds it."""

    model_config = ConfigDict(extra="forbid")

    body: str = Field(default="", max_length=MAX_PREVIEW_BODY)
    held: bool = False


@router.post("/markdown/preview")
def preview_markdown(
    req: MarkdownPreviewRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The text part and the HTML part that a send of ``body`` makes. The
    HTML is null for a body with no real structure, and for a held card.

    A plain ``def``: FastAPI runs it in its thread pool. The converter takes
    up to about 0.7 s for a 40,000-character table, and the card asks again
    after each pause in typing, so it must not hold the event loop."""
    parts = mail_bodies(req.body)
    return {"text": parts.text, "html": None if req.held else parts.html}


__all__ = ["MAX_PREVIEW_BODY", "MarkdownPreviewRequest", "preview_markdown"]
