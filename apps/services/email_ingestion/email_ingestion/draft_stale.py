"""A stored draft body that an edit in the mail app made stale (task 6416).

The cause. Outlook syncs the headers of a mail and no body. The upsert
(``persist._SYNCED_COLUMNS``) keeps a stored body when the incoming one is
empty. So a draft that the member edits in Outlook keeps the OLD body in
``email_messages``. A chat card then showed that old body, and a signed send
wrote it back over the edit at the provider.

With ``EMAIL_DRAFT_STALE_BODY_ORGS`` on:

1. The sync empties the stored body of a draft whose date moved forward
   (``persist._DRAFT_STALE``). The date of an Outlook draft is its last
   change (``providers/outlook.py::_graph_date``). An empty body reads as
   missing, so each reader fetches it live.
2. ``GET /email/drafts/seal`` and ``POST /email/drafts/send`` read an empty
   draft body live from the provider before they use it
   (``gateway.routes.email.draft_body.refresh_empty_draft``). A failed read
   sends nothing.
3. The local copy of a draft that Metorite saves takes ``clock_timestamp()``
   as its date, so its own save never looks like an edit to the next sync.

The flag is off by default. Off, each path behaves as before.
Fence: ``tests/unit/test_email_draft_stale_body.py``.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def draft_stale_body_on(org: object = None) -> bool:
    """True when ``EMAIL_DRAFT_STALE_BODY_ORGS`` holds organization *org*.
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
            str(getattr(get_settings(), "email_draft_stale_body_orgs", "") or ""), star=True
        )
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        logger.warning("email.draft_stale_flag_unreadable", exc_info=True)
        return False
