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
