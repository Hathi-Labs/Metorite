"""The one owner of ``max_days``: how far back a mailbox may sync.

Spec: ``project-docs/specs/email_app_master_plan.md`` §14.4.5 item 1 and
§14.6.6 (WS-17 HIST-1, task 5262). Owner decisions D-EM-54 and D-EM-56.

``import_window.py`` owns the rules of the window and ``html_tier.py`` owns
the HTML hot window. This module imports both, so neither of those two
imports the other (§14.4.1).

:func:`window_max_days` gives the ``max_days`` of ``import_window.sync_floor``.
No other code picks ``max_days``. The callers are the scheduler (each sync
and each member act) and the estimate route (the bound of a new choice).

It fails closed. While ``EMAIL_SYNC_WINDOW_CHOICE`` is off, or while
``html_tier.hot_only()`` is false, each answer is ``CEILING_DAYS``. So with
the flag off, every floor is the floor of today.

Fences: ``tests/unit/test_email_import_floor.py`` and
``tests/unit/test_email_import_estimate.py``.
"""

from __future__ import annotations

import math
from typing import Any

from email_ingestion import html_tier
from email_ingestion.import_window import CEILING_DAYS, MAX_WINDOW_DAYS, _aware

__all__ = ["choice_on", "history_on", "window_max_days"]

_SECONDS_PER_DAY = 86400


def history_on() -> bool:
    """True when ``EMAIL_HISTORY_EXTEND`` is on (WS-17 HIST-2, §14.4.5b).

    The one reader of it. The extend and stop routes answer 404 while it is
    off, and the scheduler runs no history share."""
    from acb_common.settings import get_settings

    return bool(getattr(get_settings(), "email_history_extend", False))


def choice_on() -> bool:
    """True when ``EMAIL_SYNC_WINDOW_CHOICE`` is on. The one reader of it."""
    from acb_common.settings import get_settings

    return bool(getattr(get_settings(), "email_sync_window_choice", False))


def _bound_open() -> bool:
    """True when a window past ``CEILING_DAYS`` is allowed at all."""
    return choice_on() and html_tier.hot_only()


def window_max_days(row: Any | None) -> int:
    """The ``max_days`` of a mailbox, or the bound of a new choice.

    With a row (an ``email_accounts`` row, read with ``getattr``):

    * ``CEILING_DAYS`` when the flag is off, when ``hot_only()`` is false, or
      when the row has ``window_chosen_at`` or ``import_since`` NULL.
    * Else ``min(MAX_WINDOW_DAYS, max(CEILING_DAYS, <chosen days>))``. The
      chosen days are ``window_chosen_at - import_since``, rounded up to
      whole days.

    With ``None``, it gives the bound of a NEW choice: ``MAX_WINDOW_DAYS``
    when the flag is on and ``hot_only()`` is true, else ``CEILING_DAYS``.
    """
    if not _bound_open():
        return CEILING_DAYS
    if row is None:
        return MAX_WINDOW_DAYS
    chosen_at = getattr(row, "window_chosen_at", None)
    start = getattr(row, "import_since", None)
    if chosen_at is None or start is None:
        return CEILING_DAYS
    span = (_aware(chosen_at) - _aware(start)).total_seconds()
    days = math.ceil(span / _SECONDS_PER_DAY)
    return min(MAX_WINDOW_DAYS, max(CEILING_DAYS, days))
