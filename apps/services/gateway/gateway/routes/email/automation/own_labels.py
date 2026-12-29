"""The notes of the label changes that Metorite made (WS-17, task 6680).

Spec: ``email_app_master_plan.md`` §6.6.1. Dark behind ``EMAIL_OWN_LABEL_ORGS``.
With the flag off, nothing here reads or writes, and each statement of a label
write and of a sync is the one of before.

The label learner compares our copy of a mail with the read of a sync. Metorite
writes a label in two places, at the mail server and in our copy. A sync
between the two writes, or one with an older read, finds a difference that no
member made. The false lesson can come one sync later, so no time decides it.
A NOTE with a direction does: "Metorite added this label to this mail", or
"Metorite removed it" (the table ``email_own_label_changes``, migration 863).

* :func:`note` and :func:`note_all` write it, in the transaction that changes
  our copy, or in the last one before the mail server hears the change.
* :func:`settle` reads it before the learner learns. The label then teaches
  nothing in that direction. The first read that shows the change ends the note.

⚠️ **The locks.** A note is the LAST lock of a mail that a writer takes. The
statement locks the row of each mail first, and most callers hold it already. A
mail that another writer holds gets no note, so the statement waits for no mail.
So only the holder of a mail has its notes. :func:`settle` runs in a
transaction of its own, and its DELETE skips a row that a writer holds. So a
sync never waits for a note. A writer can wait a moment for the commit of that
DELETE, and it cannot deadlock, because :func:`settle` then waits for nothing.
Never write a note before the first UPDATE of the mail, and never call
:func:`settle` inside another transaction. A second UPDATE after the note is
safe, because :func:`settle` waits for nobody.
``replyzero._reconcile_thread_labels`` does that.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from gateway.routes.email.core import _log, _savepoint, _tenant_session
from sqlalchemy import text


def own_label_on(org: object = None) -> bool:
    """True when ``EMAIL_OWN_LABEL_ORGS`` names *org*. THE reader.

    A comma list of organization ids, or ``*``. Empty is off, the default. It
    reads the settings at each call, so a flag reload applies with no restart.
    *org* defaults to the bound tenant (R5). It fails closed."""
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_own_label_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


def _names(labels: Iterable[Any] | None) -> set[str]:
    """*labels* as the learner compares them."""
    return {str(lab).strip().lower() for lab in labels or () if lab}


def _silent() -> frozenset[str]:
    """The labels that get no note: the status labels. The rule of a status
    teaches no pattern (``sync._learn_from_label_changes``).

    "Follow-up" is not one of them, and "Task" is not either. No status has
    that name, so a rule that the member made can carry it, and that rule
    learns from the sender."""
    from gateway.routes.email.automation.mark_done import _CONVERSATION_LOWER

    return _CONVERSATION_LOWER - {"follow-up"}


#: One statement for all the notes of a write. Gmail and Outlook only: an IMAP
#: mail has no labels, so no read ends a note. The order of the rows is the one
#: of the mails and the names, so two writers take their notes in one order.
#: ``SKIP LOCKED``: see "The locks" above. A mail that the block changed is its
#: own already.
_NOTE_SQL = """
    INSERT INTO email_own_label_changes
           (account_id, message_id, label, removed)
    SELECT m.account_id, m.id, c.label, c.removed
      FROM unnest(CAST(:mails AS text[]), CAST(:labels AS text[]),
                  CAST(:removed AS boolean[])) AS c(mail, label, removed)
      JOIN email_messages m ON {mail}
      JOIN email_accounts a ON a.id = m.account_id
     WHERE a.provider IN ('gmail', 'microsoft')
     ORDER BY m.id, c.label, c.removed
       FOR NO KEY UPDATE OF m SKIP LOCKED
    ON CONFLICT (message_id, label, removed)
    DO UPDATE SET created_at = clock_timestamp()
"""
_NOTE = text(_NOTE_SQL.format(mail="m.id = CAST(c.mail AS uuid)"))
#: The same, for the provider ids of the mails of one mailbox.
_NOTE_BY_PROVIDER_ID = text(_NOTE_SQL.format(mail=(
    "m.account_id = CAST(:aid AS uuid) AND m.provider_message_id = c.mail")))


async def note(
    db: Any, message_id: Any, *,
    added: Iterable[str] = (), removed: Iterable[str] = (),
) -> None:
    """Metorite added the labels *added* to a mail, and took *removed* off.

    Call it in the block of the change, right AFTER the UPDATE of
    ``categories``, and only when the mail server heard the change or will hear
    it. A name in both lists is off, as in the PATCH route. A status label gets
    no note (:func:`_silent`)."""
    await note_all(db, {message_id: (added, removed)})


async def note_all(
    db: Any, changes: Mapping[Any, tuple[Iterable[str], Iterable[str]]], *,
    account_id: str | None = None,
) -> None:
    """:func:`note` for the mails of a thread: ``{mail: (added, removed)}``, in
    one statement. With *account_id*, each key is the provider id of a mail of
    that mailbox, and else it is the id of our row.

    It runs in a savepoint, and a fault is logged: the label write goes on.
    With the flag off, or with no label to name, it runs no statement."""
    if not changes or not own_label_on():
        return
    silent = _silent()
    rows: list[tuple[str, str, bool]] = []
    for mail, (added, removed) in changes.items():
        off = _names(removed) - silent
        rows += [(str(mail), name, False) for name in _names(added) - silent - off]
        rows += [(str(mail), name, True) for name in off]
    if not rows:
        return
    params: dict[str, Any] = {
        "mails": [mail for mail, _, _ in rows],
        "labels": [name for _, name, _ in rows],
        "removed": [gone for _, _, gone in rows]}
    if account_id is not None:
        params["aid"] = account_id
    try:
        async with _savepoint(db):
            await db.execute(
                _NOTE if account_id is None else _NOTE_BY_PROVIDER_ID, params)
    except Exception as exc:
        _log.warning("email.own_label_note_failed", mails=len(changes),
                     message_id=str(next(iter(changes))),
                     error_type=type(exc).__name__)


#: The open notes of the mails of a sync, oldest first, and each note of the
#: mailbox that is 30 days old, with no ``pid``. ``old``: the sync began more
#: than 10 minutes after the note, so its push landed long ago, or it never
#: will. ``before``: the sync began after the note. Two halves, because one OR
#: read each mail of the mailbox.
_OPEN = text("""
    SELECT n.message_id, n.label, n.removed, n.created_at,
           m.provider_message_id AS pid,
           COALESCE(n.created_at < CAST(:started AS timestamptz)
                                   - interval '10 minutes', false) AS old,
           COALESCE(n.created_at <= CAST(:started AS timestamptz), true) AS before
      FROM email_messages m
      JOIN email_own_label_changes n ON n.message_id = m.id
     WHERE m.account_id = CAST(:aid AS uuid)
       AND m.provider_message_id = ANY(CAST(:pids AS text[]))
     UNION ALL
    SELECT n.message_id, n.label, n.removed, n.created_at, NULL, true, true
      FROM email_own_label_changes n
     WHERE n.account_id = CAST(:aid AS uuid)
       AND n.created_at < now() - interval '30 days'
     ORDER BY created_at
""")

#: ``SKIP LOCKED``: a writer that holds the row gives it a new time, so the
#: row must stay. ``created_at``: a writer did that since the read.
_END = text("""
    DELETE FROM email_own_label_changes
     WHERE (message_id, label, removed) IN (
        SELECT n.message_id, n.label, n.removed
          FROM email_own_label_changes n
          JOIN unnest(CAST(:mids AS uuid[]), CAST(:labels AS text[]),
                      CAST(:removed AS boolean[]), CAST(:ats AS timestamptz[]))
               AS s(message_id, label, removed, created_at)
            ON s.message_id = n.message_id AND s.label = n.label
           AND s.removed = n.removed AND s.created_at = n.created_at
           FOR UPDATE OF n SKIP LOCKED)
""")


def _judge(message: Any, label: str, notes: list[Any]) -> list[Any]:
    """Take *label* out of the moves of *message* in each direction that a note
    of *notes* names, oldest first. Returns the notes that end.

    *notes* holds one row, or one of each direction. When the newest one is
    old, both changes landed long ago. A label in the OLDER state then came from
    the member, so only the newest judges, and both end.

    Both also end when a read from after the newest one shows it. An older read
    shows the state from before BOTH, and the next read can still show the
    state between them. So it ends neither."""
    newest = notes[-1]
    moves = getattr(message, "label_moves", None)
    if moves is not None:
        mute = {n.removed for n in ([newest] if newest.old else notes)}
        message.label_moves = tuple(
            names - {label} if removed in mute else names
            for removed, names in enumerate(moves))
    if newest.old:
        return notes
    wears = label in _names(getattr(message, "categories", None))
    if newest.removed != wears:
        if len(notes) == 1 or newest.before:
            return notes
        return [n for n in notes if n.old]
    return [n for n in notes if n.old or n.removed != wears]


async def settle(
    account_id: str, changes: list, started_at: datetime | None,
) -> None:
    """Take each label change of Metorite out of ``label_moves`` of *changes*,
    the ``(message, old labels)`` pairs of a sync that began at *started_at*,
    and end the notes that the read shows.

    One SELECT for a sync, and one DELETE when a note ends. With the flag off
    it opens no session. A fault is logged, and the learner learns as before."""
    if not changes or not own_label_on():
        return
    try:
        pids = sorted({pid for m, _ in changes
                       if (pid := getattr(m, "provider_message_id", None))})
        async with _tenant_session() as db:
            rows = (await db.execute(_OPEN, {
                "aid": str(account_id), "pids": pids,
                "started": started_at})).fetchall()
            if not rows:
                return
            notes: dict[str, dict[str, list[Any]]] = {}
            for row in (r for r in rows if r.pid is not None):
                notes.setdefault(row.pid, {}).setdefault(row.label, []).append(row)
            ended = {n for n in rows if n.pid is None}
            for message, _old in changes:
                mine = notes.get(getattr(message, "provider_message_id", None), {})
                for label, found in mine.items():
                    ended.update(_judge(message, label, found))
            if ended:
                gone = sorted(ended, key=lambda n: n.created_at)
                await db.execute(_END, {
                    "mids": [str(n.message_id) for n in gone],
                    "labels": [n.label for n in gone],
                    "removed": [n.removed for n in gone],
                    "ats": [n.created_at for n in gone]})
    except Exception as exc:
        _log.warning("email.own_label_read_failed", account_id=str(account_id),
                     error_type=type(exc).__name__)
