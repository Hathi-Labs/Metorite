"""The one test of a sign-in failure, and the wait after one (task 4211).

A mailbox whose sign-in failed stays dead until the member connects it
again. The sync loop tried it once an hour for ever, and a gateway restart
started the backoff again at the normal interval. This module holds:

* ``is_auth_failure``: the one classifier of a sync error. The scheduler
  and the Email app (``gateway.routes.email.transport.accounts``) both read
  it, so the loop waits exactly when the banner asks for a reconnect.
* ``auth_wait_left``: the ladder of the wait, from the database rows. A
  restart reads the same rows, so the wait survives it.

The module is pure. It opens no session and imports no provider.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

#: The error text of a refused ``authenticate``. The scheduler raises it, and
#: :data:`AUTH_FAILURE` matches it, so the two cannot drift.
SIGN_IN_FAILED_ERROR = "Provider authentication failed"

#: The texts of a sync error that mean the sign-in failed. The scheduler
#: writes ``str(exc)``: a refusal of ``authenticate``, a 400 or a 401 of the
#: token endpoint of Microsoft or Google, or a blob with no refresh token.
#: A 5xx or a 429 of the token endpoint is no refusal, so the endpoint
#: counts only with a 400 or a 401. A sign-in check that got no answer
#: (``providers.base.ProviderSignInUnchecked``) writes no text of this list.
AUTH_FAILURE = re.compile(
    re.escape(SIGN_IN_FAILED_ERROR)
    + r"|Client error '40[01][^']*' for url '[^']*"
    r"(?:oauth2/v2\.0/token|oauth2\.googleapis\.com/token|accounts\.google\.com/o/oauth2)"
    r"|Missing OAuth credentials|invalid_grant"
    r"|AADSTS(?:50173|50076|50078|50079|700082|70008|54005|65001|500011)\b",
    re.IGNORECASE,
)

#: The wait of the loop after 1, 2, and 3 or more sign-in failures in a
#: row: 1 hour, 6 hours, then 24 hours for each later failure.
AUTH_WAIT_LADDER_SECS: tuple[int, ...] = (3600, 6 * 3600, 24 * 3600)

#: The newest sync-log rows that the wait reads. The ladder stops at 3
#: failures, so 20 rows leave room for the rows of other errors.
AUTH_WAIT_LOG_ROWS = 20


def is_auth_failure(text: str | None) -> bool:
    """True when *text*, a sync error, says the sign-in failed."""
    return bool(AUTH_FAILURE.search(text or ""))


def needs_reconnect(sync_status: str | None, sync_error: str | None) -> bool:
    """True when the last sync of the mailbox failed on the sign-in.

    A 429 or a 503 during an import also writes ``sync_status = 'error'``,
    and a send still works then, so only a sign-in failure counts."""
    return sync_status == "error" and is_auth_failure(sync_error)


def auth_wait_secs(failures: int) -> int:
    """The wait after *failures* sign-in failures in a row. 0 for none."""
    if failures <= 0:
        return 0
    ladder = AUTH_WAIT_LADDER_SECS
    return ladder[min(failures, len(ladder)) - 1]


def auth_failures_in_a_row(
    log_rows: Iterable[Any],
) -> tuple[int, datetime | None]:
    """Count the sign-in failures since the last success.

    *log_rows* are sync-log rows, newest first, each with ``status``,
    ``error_message`` and ``started_at``. A ``success`` row stops the count.
    A ``running`` row and the row of another error do not count, and do not
    stop it. Returns the count and the ``started_at`` of the newest failure.
    """
    count = 0
    newest: datetime | None = None
    for row in log_rows:
        if row.status == "success":
            break
        if row.status == "error" and is_auth_failure(row.error_message):
            count += 1
            if newest is None:
                newest = row.started_at
    return count, newest


def auth_wait_left(
    sync_status: str | None, sync_error: str | None,
    log_rows: Iterable[Any], now: datetime,
) -> float | None:
    """The seconds until the loop may try a dead mailbox again, or None.

    None when the mailbox does not show a sign-in failure now (a reconnect
    clears ``sync_error``, and a success does too), when the log holds no
    failure since the last success, or when the next try is due."""
    if not needs_reconnect(sync_status, sync_error):
        return None
    failures, newest = auth_failures_in_a_row(log_rows)
    if not failures or newest is None:
        return None
    due = newest + timedelta(seconds=auth_wait_secs(failures))
    left = (due - now).total_seconds()
    return left if left > 0 else None
