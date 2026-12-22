"""The body of an unsent draft on an open (task 6224 PR 2).

The cause. Outlook syncs the headers of a mail and no body. The body backfill
(``email_ingestion.body_backfill``) then fills the body of each mail, but it
skips the Drafts folder on purpose. A member edits a draft, the list of Graph
carries no body, and the upsert keeps a stored body that is not empty
(``persist``). So a stored draft body goes stale. On one production mailbox,
165 of 189 drafts held only the 200-character ``snippet``.

The fix is a read, not a backfill. With ``EMAIL_DRAFT_LIVE_BODY_ORGS`` on:

1. The open (``transport/messages.py::get_message``) reads the body of a draft
   from the provider at EACH open, so the answer never carries a stale body.
   It reads the body alone (``get_message_body``), and it keeps the files and
   the ``has_attachments`` flag as they are.
2. An open that fetched HTML and no text makes the text from the HTML, as the
   sync upsert and the backfill already do. Before this, a hot Outlook row
   stored HTML only, and the chat's ``read_email`` showed the snippet.

The flag is off by default. Off, the open behaves as before.
Fence: ``tests/unit/test_email_draft_body.py``.

Task 6416 (``email_ingestion.draft_stale``). Under
``EMAIL_DRAFT_STALE_BODY_ORGS`` the sync empties the stored body of a draft
that the member edited in the mail app. :func:`live_body_of_empty_draft` is
the read of such a body for ``/drafts/seal`` and ``/drafts/send``. Fence:
``tests/unit/test_email_draft_stale_body.py``.
"""

from __future__ import annotations

from typing import Any

#: The folder keys of an unsent draft. ``canonical_folder`` gives ``drafts``,
#: and an old row can hold ``draft``.
DRAFT_FOLDERS = frozenset({"drafts", "draft"})


def is_draft(folder: Any) -> bool:
    """True when *folder* is the Drafts folder."""
    return str(folder or "").strip().lower() in DRAFT_FOLDERS


def draft_live_body_on(org: object = None) -> bool:
    """True when ``EMAIL_DRAFT_LIVE_BODY_ORGS`` holds organization *org*.
    THE reader of the flag.

    The value is a comma list of organization ids, or ``*`` for each one.
    Empty means off, the default. It reads the settings at each call, so a
    SIGHUP applies a change (``docs/flag_reload.md``). *org* defaults to the
    bound tenant, and no request field reaches it (R5). It fails closed: a
    fault, or no tenant under a list of ids, reads as off.
    """
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_draft_live_body_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


#: The answer of ``/drafts/send`` and ``/drafts/seal`` when the provider did
#: not give the body of a draft whose stored body is empty (task 6416).
DRAFT_BODY_UNREAD_DETAIL = (
    "The mail provider did not give the text of this draft. Nothing was sent. "
    "Try again in a moment.")

#: The guarded write of a live draft body. Only over the body that the route
#: read: a save of the draft meanwhile wrote a newer body (task 6224 PR 2).
_STORE_LIVE_DRAFT_SQL = """UPDATE email_messages
   SET body_text = :bt, {html_set}, updated_at = now()
 WHERE id = :id AND COALESCE(body_text, '') = :seen"""


async def live_body_of_empty_draft(
    db: Any, provider: Any, draft_id: str, provider_message_id: str,
    body_text: Any, *, org: object = None,
) -> str | None:
    """The live text of a draft whose stored body is empty, or None.

    Task 6416. None means: use the stored row as before. That is when
    ``EMAIL_DRAFT_STALE_BODY_ORGS`` does not hold *org*, when the stored text
    is not empty, or when the provider checks each read of a stored mail
    (IMAP, which syncs the whole body). Else it reads the body alone from the
    provider, THE one read of a stored mail (``read_stored_mail``), within
    ``BODY_FETCH_TIMEOUT_S``. A failed or slow read RAISES, so the caller
    shows and sends nothing. An HTML-only body gives a text made from the
    HTML, as the open stores it. A text that is not empty is stored the
    guarded way, on the session of the caller. *provider* is signed in."""
    import asyncio

    from email_ingestion import html_tier
    from email_ingestion.body_backfill import _html_to_text
    from email_ingestion.draft_stale import draft_stale_body_on
    from email_ingestion.persist import (
        MAX_BODY_HTML_BYTES,
        MAX_BODY_TEXT_BYTES,
        strip_nul,
        truncate_body,
    )
    from email_ingestion.providers.base import read_stored_mail, reads_check_stored_mail
    from gateway.routes.email.core import BODY_FETCH_TIMEOUT_S
    from sqlalchemy import text

    seen = str(body_text or "")
    if seen.strip() or not draft_stale_body_on(org) or reads_check_stored_mail(provider):
        return None
    live = await asyncio.wait_for(
        read_stored_mail(provider, provider_message_id, None, body_only=True),
        BODY_FETCH_TIMEOUT_S)
    html = truncate_body(getattr(live, "body_html", None) or None, MAX_BODY_HTML_BYTES)
    body = truncate_body(getattr(live, "body_text", None) or "", MAX_BODY_TEXT_BYTES) or ""
    if not body.strip() and html:
        body = truncate_body(_html_to_text(html), MAX_BODY_TEXT_BYTES) or ""
    if body.strip():
        await db.execute(text(_STORE_LIVE_DRAFT_SQL.format(
            html_set=html_tier.COLD_SAFE_HTML_SET)), {
            "id": draft_id, "bt": strip_nul(body), "bh": strip_nul(html),
            "html_cold_before": html_tier.cold_before(), "seen": seen,
        })
    return body
