"""The switch of the stored text of mail attachments (``mail_intelligence.md``
§5.1, MIQ-2, task 5656).

``EMAIL_ATTACHMENT_TEXT_ORGS`` is a comma list of organization ids. ``*`` opens
every org. Empty opens none. The default is OFF. :func:`email_attachment_text_on`
is THE one reader. It reads the settings on each call, so a reload of the
settings (SIGHUP) takes effect with no restart.

Five callers ask it, and each one asks before it runs any SQL on
``email_attachment_texts``: the post-sync hook and the job of
``routes/email/transport/attachment_texts.py``, with the bound tenant, and the
text route of ``routes/email/transport/attachments.py``, with the org of the
session. The facts job ``routes/email/automation/insights_job.py`` (MIQ-9f,
task 6481) asks it for each file, with the bound tenant. The operator script
``scripts/backfill_email_attachment_texts.py`` (MIQ-3, task 5657) asks it at its
start, for each org that it names. None takes the org from request input (R5).
A fault reads as off. A value other than empty on a box is gate
``enforcement-flip`` (``work_plan.md`` §6), and it waits for Q-MIQ-1 and for the
MIQ-1 gain. It also waits for task 6595 (a wrong total from a scan) and for task
6500 (a body with no number and a scan with a number count twice).

It is separate from ``EMAIL_LARGE_ATTACHMENT_READ_ORGS``, which lets the text
route read a file of more than 15 MB. Fences:
``tests/unit/test_email_attachment_texts_r8.py``,
``tests/unit/test_email_insights_job.py`` and
``tests/unit/test_flag_reload.py``.
"""

from __future__ import annotations

from acb_common._log import get_logger

_log = get_logger(__name__)

#: The entry that opens every org.
ALL = "*"


def email_attachment_text_on(organization_id: object) -> bool:
    """True when ``EMAIL_ATTACHMENT_TEXT_ORGS`` holds the org, or holds ``*``.

    It fails closed: an empty org, an empty list, an org that the list does
    not name and a fault in the settings read each give False."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "email_attachment_text_orgs", "") or "")
    except Exception:  # never store or serve a text after a fault
        _log.warning("email_attachment_text.flag_read_failed")
        return False
    listed = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return ALL in listed or org in listed
