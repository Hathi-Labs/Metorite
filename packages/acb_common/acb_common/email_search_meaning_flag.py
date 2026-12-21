"""The switch of "email search finds by meaning" (``mail_intelligence.md``
§5.4, MIQ-5a, task 5690).

``EMAIL_SEARCH_MEANING_ORGS`` is a comma list of organization ids. ``*`` opens
every org. Empty opens none. The default is OFF. :func:`email_search_meaning_on`
is THE one reader. It reads the settings on each call, so a reload of the
settings (SIGHUP) takes effect with no restart.

Two callers ask :func:`email_search_meaning_ready`, which also needs
``EMAIL_SEMANTIC_SEARCH_ENABLED``: ``GET /email/search``
(``routes/email/transport/search.py``), with the org of the session, and
``query_inbox`` of the email agent, with the bound tenant of the run. Neither takes the org from request input (R5). A
fault reads as off. A value other than empty on a box is gate
``enforcement-flip`` (``work_plan.md`` §6). Fences:
``tests/unit/test_email_search_meaning.py``,
``tests/unit/test_email_search_meaning_r8.py`` and
``tests/unit/test_flag_reload.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"


def email_search_meaning_on(organization_id: object) -> bool:
    """True when ``EMAIL_SEARCH_MEANING_ORGS`` holds the org, or holds ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "email_search_meaning_orgs", "") or "")
    except Exception:  # never open the read after a fault
        _log.warning("email_search_meaning.flag_read_failed")
        return False
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return ALL in listed or org in listed


def email_search_meaning_ready(organization_id: object) -> bool:
    """True when a search may add hits by meaning for the org.

    :func:`email_search_meaning_on` must hold the org, and
    ``EMAIL_SEMANTIC_SEARCH_ENABLED`` must be on, because the mail vectors
    exist only then. The route (``search.meaning_allowed``) and
    ``query_inbox`` both ask this one check, so the chat never sends
    ``hybrid`` that the route would not use. It fails closed."""
    if not email_search_meaning_on(organization_id):
        return False
    try:
        from acb_common import get_settings

        return getattr(get_settings(), "email_semantic_search_enabled", False) is True
    except Exception:  # never open the read after a fault
        _log.warning("email_search_meaning.semantic_read_failed")
        return False
