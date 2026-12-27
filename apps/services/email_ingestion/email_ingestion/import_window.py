"""The import window of a mailbox: how far back a path may write mail.

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.7 (WS-17 EM-T6a).
Owner decisions D-EM-10 and D-EM-11 (§10.2).

This module is the ONE owner of four rules. Do not copy them:

* **The ceiling (D-EM-10).** No path writes a message older than 6 months: the
  sync core, Clean older mail, Process past emails and the "Load older"
  backfill of a folder (``transport/folders.py``). A month is 30 days, so the
  ceiling is ``now - 180 days``.
* **The range (D-EM-11).** The member chooses 0 to 6 months at the first
  connect, and the default is 1. :func:`since_for_months` turns the choice
  into the date that the callback writes to ``email_accounts.import_since``.
* **The floor.** A member act (Process past emails, Clean older mail) can pass
  an explicit ``since``. Its floor is the later of that ``since`` and
  ``now - max_days``. Every other sync takes the choice of the member: the
  later of ``import_since`` and ``now - max_days``. A row with
  ``import_since`` NULL connected before EM-T6, and ``now - max_days`` alone
  binds it.
* **An import that is not finished (WS-17 EM-T6g part A, D-EM-83).** Its
  ``max_days`` count from the day of the choice, and not from now (owner,
  2026-12-27). So an import that stood still reads down to the chosen start.
  :func:`choice_anchor` is the ONE owner of that day, and
  :func:`sync_floor` takes it as ``anchor``. Only a first import and a
  history run pass one. The recurring sweep and each member act never do.
* **The start (WS-MIQ MIQ-9s, D-EM-82).** :func:`held_from` says how far back
  the imported mail goes with no gap. It is not ``import_since``: that is the
  date that was asked for, and an import that runs did not reach it yet.

``max_days`` is ``CEILING_DAYS`` (180) by default. Only
``window_policy.window_max_days`` picks another value, up to
``MAX_WINDOW_DAYS`` (730), for a mailbox with a chosen window (WS-17 HIST-1,
§14.4.5 item 1, D-EM-54 and D-EM-56). This module does not import
``html_tier.py``, and ``html_tier.py`` does not import this module.

**History (WS-17 HIST-2, D-EM-74).** An extend of the window brings in
older mail, and that mail is history. :func:`history_sql` is the ONE
predicate of history. After a pause longer than ``max_days``,
:func:`sweep_floor` goes back to the last good sync (EM-T6i, D-EM-86). It
keeps the recurring sweep
above ``history_before``. :func:`history_cut_sql` is the ONE test of a history
run that a Stop ended. No other module writes a copy of any of the three.

**The end of an import (WS-17 EM-T6g, D-EM-83).** ``done`` means "read with no
gap down to ``import_since``". :func:`true_start_sql` is the ONE text that an
end uses to write the start that the import really reached, and
:func:`share_moved` is the ONE test that a share may pause.

The sync core passes the floor on every sync, deep or shallow, and drops a
message older than the floor before it writes (:func:`below_floor`). Fence:
``tests/unit/test_email_import_floor.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

__all__ = [
    "CEILING_DAYS",
    "DAYS_PER_MONTH",
    "DEFAULT_IMPORT_MONTHS",
    "MAX_IMPORT_MONTHS",
    "MAX_WINDOW_DAYS",
    "WINDOW_PRESET_MONTHS",
    "HeldFrom",
    "below_floor",
    "ceiling",
    "choice_anchor",
    "cut_start_sql",
    "first_connect_columns",
    "held_from",
    "history_cut_sql",
    "history_sql",
    "is_import_months",
    "share_moved",
    "since_for_months",
    "sweep_floor",
    "sync_floor",
    "true_start_sql",
]

#: The code counts a month as 30 days (D-EM-10).
DAYS_PER_MONTH = 30

#: The member may choose 0 to this many months (D-EM-11).
MAX_IMPORT_MONTHS = 6

#: The range when the member chose nothing, and the range of an OAuth state
#: that was signed before EM-T6a (D-EM-11).
DEFAULT_IMPORT_MONTHS = 1

#: The floor of a mailbox with no chosen window: no sync writes a message
#: older than this many days (D-EM-10, D-EM-54). It is a named constant, and
#: it no longer comes from ``MAX_IMPORT_MONTHS`` (§14.4.5 item 1).
CEILING_DAYS = 180

#: The margin of a floor that counts from the day of the choice. A connect
#: counts ``import_since`` in Python a moment before the database writes
#: ``created_at``, and a custom start is a whole day. Without it, the import
#: ends some seconds or hours above the start that the member chose.
CHOICE_MARGIN = timedelta(days=1)

#: The longest window that a member can choose: 24 months of 30 days
#: (D-EM-56). Only ``window_policy.window_max_days`` gives it.
MAX_WINDOW_DAYS = 730

#: The preset windows of the estimate, in months of 30 days. D-EM-54 names
#: 1, 3, 6 and 12 for the connect, and D-EM-74 adds 24 for an extend. A
#: caller shows only the presets inside ``window_policy.window_max_days``.
WINDOW_PRESET_MONTHS = (1, 3, 6, 12, 24)


def _now(now: datetime | None) -> datetime:
    return datetime.now(UTC) if now is None else _aware(now)


def _aware(value: datetime) -> datetime:
    """``value`` in UTC. A naive value is read as UTC.

    Every value this module returns is in UTC, because a provider writes the
    wall time of the floor with a ``Z`` (``outlook.py`` ``list_messages``). A
    floor in another zone would then move by its offset.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def is_import_months(value: Any) -> bool:
    """True when ``value`` is an integer from 0 to 6. A bool is not one."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= MAX_IMPORT_MONTHS
    )


def ceiling(now: datetime | None = None) -> datetime:
    """The oldest date that any sync may write: ``now - 180 days``."""
    return _now(now) - timedelta(days=CEILING_DAYS)


def since_for_months(months: int, now: datetime | None = None) -> datetime:
    """The ``import_since`` of a range of ``months``: ``now - 30 * months days``.

    Raises:
        ValueError: ``months`` is not an integer from 0 to 6.
    """
    if not is_import_months(months):
        raise ValueError(f"an import range is 0 to {MAX_IMPORT_MONTHS} months")
    return _now(now) - timedelta(days=DAYS_PER_MONTH * months)


def first_connect_columns(
    months: int, now: datetime | None = None,
) -> dict[str, Any]:
    """The import columns of a NEW mailbox with a range of ``months``.

    The OAuth callback and the IMAP create route write them (EM-T6a items 9
    and 10, task 5225). A range of 0 imports no old mail, so the first import
    is done at once.

    Raises:
        ValueError: ``months`` is not an integer from 0 to 6.
    """
    nothing_old = months == 0
    return {
        "import_since": since_for_months(months, now),
        "initial_sync_done": nothing_old,
        "import_phase": "done" if nothing_old else None,
    }


def choice_anchor(row: Any, now: datetime | None = None) -> datetime | None:
    """The day from which the window of an import that is not finished counts
    (WS-17 EM-T6g part A, owner answer of 2026-12-27 on task 6929).

    ``row`` is an ``email_accounts`` row, read with ``getattr``. The day is
    ``window_chosen_at``, else ``created_at``, because a first connect writes
    no ``window_chosen_at``. It is never in the future.

    None says "count from now". A row with ``import_since`` NULL made no
    choice, so an old ``created_at`` must not open its floor. A new range of
    an IMAP mailbox writes ``import_since`` only, so its day can be too early.
    That is harmless, because ``import_since`` always binds."""
    if getattr(row, "import_since", None) is None:
        return None
    chosen = getattr(row, "window_chosen_at", None) or getattr(
        row, "created_at", None)
    return None if chosen is None else min(_aware(chosen), _now(now))


def sync_floor(
    *,
    since: datetime | None,
    import_since: datetime | None,
    now: datetime | None = None,
    max_days: int = CEILING_DAYS,
    anchor: datetime | None = None,
) -> datetime:
    """The floor of one sync. With no ``anchor`` it is never older than
    ``now - max_days``.

    ``since`` is the explicit floor of a member act, or ``None``. With no
    ``since``, the choice of the member (``import_since``) binds. With neither,
    ``now - max_days`` binds. So the floor still rolls.

    ``max_days`` is ``CEILING_DAYS`` by default. A caller passes
    ``window_policy.window_max_days(row)`` and never a number of its own
    (§14.4.5 item 1).

    ``anchor`` is :func:`choice_anchor` of the mailbox, and only an import
    that is not finished passes it. The floor is then never older than
    ``anchor - max_days - 1 day``, so it does not roll.
    """
    top = _now(now) - timedelta(days=max_days)
    if anchor is not None:
        top = _aware(anchor) - timedelta(days=max_days) - CHOICE_MARGIN
    chosen = since if since is not None else import_since
    if chosen is None:
        return top
    # ``_aware`` converts to UTC, so the floor is in UTC whatever the zone of
    # ``since`` was.
    return max(_aware(chosen), top)


class HeldFrom(NamedTuple):
    """The start of the imported mail of one mailbox (:func:`held_from`)."""

    #: The instant, or None when no start is known.
    start: datetime | None
    #: ``done``, ``running`` or ``limit``.
    state: str
    #: True when ``start`` is the date of the oldest mail, not of an import.
    by_mail: bool = False


def held_from(
    *,
    initial_sync_done: bool | None,
    import_phase: str | None,
    import_since: datetime | None,
    import_reached_at: datetime | None,
    oldest_mail: datetime | None,
) -> HeldFrom:
    """The point down to which the import of a mailbox read with no gap
    (``mail_intelligence.md`` §6.2, D-EM-82).

    ⚠️ ``import_since`` is what was ASKED FOR. An extend writes the new, earlier
    date there before it reads one mail. So it is the start only after the end
    of the import. Before that, the start is ``import_reached_at``. An extend
    writes its old start there, so it has one before its first batch. A first
    import has none before its first batch, and neither has an extend of a
    mailbox with no ``import_since``: the start is then None. Never fall back
    to ``import_since`` there.

    ⚠️ Only ``done`` is an end. A phase that this code does not know counts as
    not finished, because a start that is too early hides missing mail. A NULL
    phase with ``initial_sync_done`` is a mailbox from before the phases.

    ``oldest_mail`` counts only for an ended import with no ``import_since``: a
    mailbox from before that column. Its import had another floor, and nothing
    stored it.
    """
    if initial_sync_done and (import_phase or "done") == "done":
        if import_since is not None:
            return HeldFrom(_aware(import_since), "done")
        oldest = None if oldest_mail is None else _aware(oldest_mail)
        return HeldFrom(oldest, "done", by_mail=oldest is not None)
    state = "limit" if import_phase == "limit" else "running"
    if import_reached_at is None:
        return HeldFrom(None, state)
    # A removal of older mail moves ``import_since`` past the point it reached.
    reached = _aware(import_reached_at)
    return HeldFrom(reached if import_since is None
                    else max(reached, _aware(import_since)), state)


def below_floor(received_at: datetime | None, floor: datetime) -> bool:
    """True when a message received at ``received_at`` is older than ``floor``.

    A message with no ``received_at`` is never below the floor, so the core
    keeps it.
    """
    if received_at is None:
        return False
    return _aware(received_at) < _aware(floor)


def long_pause(watermark: datetime | None, rolled: datetime | None) -> bool:
    """True when the last good sync (``watermark``) is older than ``rolled``,
    the floor of a normal cycle (WS-17 EM-T6i, D-EM-86). An import of the
    window then leaves a part of the pause out."""
    return (watermark is not None and rolled is not None
            and _aware(watermark) < _aware(rolled))


def sweep_floor(
    floor: datetime, history_before: datetime | None, *,
    rolled: datetime | None = None, watermark: datetime | None = None,
    import_since: datetime | None = None, now: datetime | None = None,
) -> datetime:
    """The floor of the recurring sweep: the later of ``floor`` and
    ``history_before`` (WS-17 HIST-2, §14.4.5b).

    ``rolled`` is ``now - max_days``, and ``watermark`` is the last good sync.
    A watermark older than ``rolled`` is a long pause (``long_pause``).
    The sweep then goes back to the watermark, ``MAX_WINDOW_DAYS`` at most, or
    the first months of the pause never come in. ``import_since`` still binds,
    so a removal keeps its date. With a newer watermark, the answer is the one
    of a normal cycle.

    ``floor`` must not come from the range of a member act, because the end of
    each sweep moves the watermark past the pause. The caller takes that range
    only when it goes further back than a normal cycle.

    The extend act moves ``import_since`` earlier. Only the history run and a
    deep sync may read below the old start, so the sweep keeps it as its
    floor. A mailbox with ``history_before`` NULL keeps ``floor``."""
    if watermark is not None and long_pause(watermark, rolled):
        floor = max(_aware(watermark), _now(now) - timedelta(days=MAX_WINDOW_DAYS))
        if import_since is not None:
            floor = max(floor, _aware(import_since))
    if history_before is None:
        return floor
    return max(_aware(floor), _aware(history_before))


def share_moved(reached: datetime | None, until: datetime | None) -> bool:
    """True when a share of an import may pause (WS-17 EM-T6g).

    ``until`` is the point where the share began, and ``reached`` is the point
    that it wrote. The next share begins at the whole second of ``reached``,
    because a provider filters by the second. So the point must be in an
    earlier second, or the next share reads the same mails again, for ever.
    With no ``reached``, the share wrote no point, so the next one would begin
    where this one began."""
    if reached is None:
        return False
    if until is None:
        return True
    return (_aware(reached).replace(microsecond=0)
            < _aware(until).replace(microsecond=0))


def true_start_sql() -> str:
    """The SET clauses of an end of an import: the start that it really
    reached (WS-17 EM-T6g part B, D-EM-83). It binds ``:floor``, the floor
    that the run used.

    * The start is the earlier of ``:floor`` and ``import_reached_at``. The
      mailbox holds each mail down to the reached point, also when the floor
      is newer after a long pause. ``LEAST`` ignores a NULL point.
    * It only moves ``import_since`` later. A NULL ``import_since`` stays
      NULL, or the rules step of the guided setup opens again.
    * ``window_chosen_at`` moves by the same time, and never past now. The
      window is ``window_chosen_at - import_since``
      (``window_policy.window_max_days``), so it keeps its length. A NULL
      stays NULL.

    Each expression reads the old row. Fence:
    ``tests/unit/test_email_import_true_start_r8.py``."""
    start = ("GREATEST(import_since,"
             " LEAST(CAST(:floor AS timestamptz), import_reached_at))")
    return (
        "import_since = CASE WHEN import_since IS NULL THEN NULL"
        f" ELSE {start} END,"
        " window_chosen_at = CASE"
        " WHEN import_since IS NULL OR window_chosen_at IS NULL"
        " THEN window_chosen_at"
        f" WHEN {start} = import_since THEN window_chosen_at"
        f" ELSE LEAST(now(), window_chosen_at + ({start} - import_since)) END"
    )


def history_sql(alias: str = "em") -> str:
    """The SQL test that the ``email_messages`` row ``alias`` is history.

    WS-17 HIST-2, §14.4.5b, D-EM-74. A message is history when both are true:

    * ``received_at < history_before`` of its mailbox.
    * ``created_at >= history_set_at`` of its mailbox. So a row that
      Metorite held before the first extend never changes its treatment.

    A mailbox with ``history_before`` NULL has no history. The row needs the
    columns ``account_id``, ``received_at`` and ``created_at``. An automatic
    path adds ``AND NOT <this>``. The text binds no parameter, and ``alias``
    must be a plain name. Fence: ``tests/unit/test_email_history_extend.py``
    (one owner) and its R8 file (the predicate itself).
    """
    if not alias.isidentifier():
        raise ValueError("history_sql takes a plain table alias")
    return (
        "EXISTS (SELECT 1 FROM email_accounts hist_ea"
        f" WHERE hist_ea.id = {alias}.account_id"
        " AND hist_ea.history_before IS NOT NULL"
        f" AND {alias}.received_at < hist_ea.history_before"
        f" AND {alias}.created_at >= hist_ea.history_set_at)"
    )


def cut_start_sql() -> str:
    """The SET clauses of a history run that a Stop or the storage limit cuts
    (WS-17 HIST-2, EM-T6i). The ONE owner of that start.

    * The start is the earlier of ``import_reached_at`` and
      ``history_before``. A run that a removal kept open before its first
      batch has the day of the extend as its point (task 6934). The mail
      between the last good sync (``history_before``) and that day is new
      mail, and the sweep brings it in only when the start is not after it.
    * It is never before ``import_since``, so the date of a removal binds.
    * Both columns get the one value, so the run reads as cut
      (:func:`history_cut_sql`). No reached point gives NULL, as before.

    Each expression reads the old row. Fence:
    ``tests/unit/test_email_long_pause_r8.py``."""
    start = ("CASE WHEN import_reached_at IS NULL THEN NULL"
             " ELSE GREATEST(import_since,"
             " LEAST(import_reached_at, history_before)) END")
    return f"import_since = {start}, import_reached_at = {start}"


def history_cut_sql(alias: str = "ea") -> str:
    """The SQL test that the last history run of the ``email_accounts`` row
    ``alias`` was cut before its date (WS-MIQ MIQ-3, ``mail_intelligence.md``
    §5.2).

    A Stop of the member and the storage limit both write one value to
    ``import_since`` and ``import_reached_at`` (:func:`cut_start_sql`), with the
    phase ``done``, so the two look the same. A run
    that ends at its date keeps ``import_since``, or moves it up to the floor
    that it read to (:func:`true_start_sql`). Both are before
    ``import_reached_at``. Each other pair of dates reads as cut: a NULL, and an
    ``import_since`` that a later removal of older mail moved up
    (``storage.advance_import_since``). An extend that read nothing after a
    long pause has the two dates equal, so it reads as cut too, and it did end
    before its date. The answer is never NULL.

    ⚠️ It fails closed in one state that the columns cannot tell apart: a run that
    ended at its date, and then a removal of mail past ``import_reached_at``, has
    the columns of a Stop with the same removal. Fence: ``test_email_attachment_backfill_r8.py`` (R8),
    with the real statement of Stop.
    """
    if not alias.isidentifier():
        raise ValueError("history_cut_sql takes a plain table alias")
    return (
        f"({alias}.history_before IS NOT NULL"
        f" AND COALESCE({alias}.import_phase, '') = 'done'"
        f" AND ({alias}.import_since < {alias}.import_reached_at) IS NOT TRUE)"
    )
