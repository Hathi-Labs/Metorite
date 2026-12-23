"""The switch of the counterpart of each mail thread (``mail_intelligence.md``
§6.2, MIQ-9a, task 5663).

``EMAIL_THREAD_COUNTERPARTS_ORGS`` is a comma list of organization ids. ``*``
opens every org. Empty opens none. The default is OFF.
:func:`email_thread_counterparts_on` is THE one reader. It reads the settings
on each call, so a reload of the settings (SIGHUP) takes effect with no restart.

The seed hook and the job of ``routes/email/automation/thread_counterparts.py``
ask it, each one before it opens a session or runs a statement. ``GET
/email/insights`` (MIQ-9b) asks it before it reads the customer of a fact. None
takes the org from request input (R5). A fault reads as off. A value other than
empty on a box is gate ``enforcement-flip`` (``work_plan.md`` §6), and it waits
for the linked share on the task. Fences:
``tests/unit/test_mail_counterpart_link_r8.py`` and
``tests/unit/test_flag_reload.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"


def email_thread_counterparts_on(organization_id: object) -> bool:
    """True when ``EMAIL_THREAD_COUNTERPARTS_ORGS`` holds the org, or ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "email_thread_counterparts_orgs", "") or "")
    except Exception:  # never write a row after a fault
        _log.warning("email_thread_counterparts.flag_read_failed")
        return False
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return ALL in listed or org in listed
