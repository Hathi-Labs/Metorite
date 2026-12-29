"""The approval mark of a Needs Reply thread (AROH-APR, APR-2, task 6425).

Spec: ``email_app_master_plan.md`` §26. Dark behind ``EMAIL_APPROVAL_ASK_ORGS``.

The thread status keeps its four values. An approval ask is a MARK on the
thread, and the one ``decide`` request of the thread status asks it as one
more boolean question (``replyzero._status_question``). There is no second
request, no fifth status and no backfill.

This module holds the parts that the status path shares:

- :func:`approval_ask_on` is THE reader of the flag. It fails closed.
- :func:`read_ask` is the read step. It gives an :class:`ApprovalAsk` only
  while the flag lists the org AND ``email.thread_status`` is ``on``. In
  ``off`` and ``shadow`` it gives None, reads nothing, and no mark exists.
  When the OWNER sent last, it gives :data:`CLEAR`: the request asks no mark,
  and the writer writes NULL (APR-2 fix round 2). When a colleague of the
  owner sent last, it asks the mark (APR-6, task 6430, §26.2 item 8).
- :func:`mark_is_asked` is the gate of the mark: the flag and the mode. The
  read step uses it, and ``replyzero.build_thread_context`` uses it for the
  recipients of a colleague's newest message.
- :class:`Verdict` is the decided ``(status, reaches_bar)`` with the mark
  beside it. It equals the plain tuple, so each caller that unpacks two
  values reads it as before.
- :func:`carry` gives the keyword of the mark for the next step, or ``{}``.
  With the flag off each call keeps the arguments of before, byte for byte.
- :func:`write_mark` gives the keyword of the mark for a status WRITE. With
  the flag on, each write of a status names the column, and only a decided
  status with a mark writes TRUE (§26.3 item 6).

The one writer of the column is ``replyzero._upsert_thread_status`` (§26.3).

APR-4 (task 6427, §26.4 items 5 to 7) adds the reads of the Approval quick
filter of Email: :data:`MARKED_MAIL_SQL`, :func:`filter_clause` and
:func:`facet_sql`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gateway.routes.email.core import NOT_OUTBOUND_SQL
from sqlalchemy import text

#: The keyword of the mark on each step of the status path.
KEYWORD = "approval"


class _NoMark:
    """The default of the mark: the request did not ask it. It differs from
    None, which is an asked mark with a probability out of 0 to 1."""

    def __repr__(self) -> str:
        return "NO_MARK"


#: The default ``approval`` of the writer: no mark, so no column is written.
NO_MARK: Any = _NoMark()


class _Clear:
    """The read step with the flag on, when the owner sent last. The
    request is the old one and asks no mark. The verdict holds the mark None,
    so the one writer writes NULL and no older TRUE stays on the row."""

    def __repr__(self) -> str:
        return "CLEAR"


#: The answer of :func:`read_ask` when the owner sent last.
CLEAR: Any = _Clear()

#: The key of the mark on the determined match of the resolver.
MATCH_KEY = "approval_ask"

#: The display name of the member who owns the mailbox, read by the account
#: id that the server holds. ``email_accounts.user_id`` is the member's
#: address, as ``engine._decide_member`` reads it.
_OWNER_NAME_SQL = (
    "SELECT au.display_name FROM email_accounts a "
    "JOIN app_user au ON lower(au.email) = lower(a.user_id) "
    "WHERE a.id = CAST(:aid AS uuid) LIMIT 1"
)

#: The clip of the owner's name in the ``decide`` state.
NAME_CLIP = 200


def approval_ask_on(org: object = None) -> bool:
    """True when ``EMAIL_APPROVAL_ASK_ORGS`` names *org*. THE reader.

    The value is a comma list of organization ids, or ``*`` for each one.
    Empty means off, the default. It reads the settings at each call, so a
    flag reload applies a change with no restart. *org* defaults to the bound
    tenant of the request or the job. No request field reaches this function
    (R5). It fails closed: a fault, or a frame with no tenant under a list of
    ids, reads as off.
    """
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_approval_ask_orgs", "") or ""), star=True
        )
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


@dataclass(frozen=True)
class ApprovalAsk:
    """The status ask also asks the mark. ``owner_name`` is the display name
    of the member who owns the mailbox, or "" when none is stored."""

    owner_name: str = ""


class Verdict(tuple):
    """A decided ``(status, reaches_bar)``, and the mark of the same answer.

    ``approval`` is True, False, or None for a probability out of 0 to 1.
    A missing or unreadable answer never makes a Verdict: the parse voids
    the whole decision (§26.2 item 7). A Verdict exists only while the flag
    is on: the request asked the mark, or the read step gave :data:`CLEAR`
    and the mark is None. It equals the plain tuple and unpacks to two values.
    """

    approval: bool | None

    def __new__(cls, status: str, reaches_bar: bool, approval: bool | None) -> Verdict:
        made = super().__new__(cls, (status, reaches_bar))
        made.approval = approval
        return made

    def __getnewargs__(self) -> tuple[str, bool, bool | None]:
        """The arguments of :meth:`__new__`, so that ``copy`` and ``pickle``
        make a Verdict with its mark."""
        return self[0], self[1], self.approval


#: What the read step gives the ask: an ask of the mark, or a clear of it.
Ask = ApprovalAsk | _Clear


def mark_is_asked() -> bool:
    """True while ``email.thread_status`` is ``on`` and the flag lists the
    bound org. In ``off`` and ``shadow`` no mark exists (§26.1). It runs no
    statement."""
    from gateway import decide_features

    return decide_features.mode_for("email.thread_status") == "on" and approval_ask_on()


async def read_ask(
    db: Any, account_id: str, *, our_side_last: bool = False, colleague_last: bool = False
) -> Ask | None:
    """The read step of the mark, in the session of the caller.

    Returns None, with no statement, while :func:`mark_is_asked` is False.
    When the owner sent last (``our_side_last`` with no ``colleague_last``),
    it returns :data:`CLEAR`, with no statement: no mark is asked, and the
    old mark is cleared. A colleague is on our side too, but a colleague can
    ask the owner for an approval, so that thread asks the mark (APR-6).
    Else it reads the owner's display name. A failed read gives an ask with
    no name, in a savepoint, so the status still asks and the caller's block
    stays usable.
    """
    from gateway.routes.email.core import _log, _savepoint

    if not mark_is_asked():
        return None
    if our_side_last and not colleague_last:
        return CLEAR
    try:
        async with _savepoint(db):
            name = (await db.execute(text(_OWNER_NAME_SQL), {"aid": account_id})).scalar()
    except Exception as exc:  # the mark is still asked, with no name
        _log.warning(
            "email.approval_owner_name_failed", account_id=account_id, error_type=type(exc).__name__
        )
        name = None
    return ApprovalAsk(owner_name=name.strip() if isinstance(name, str) else "")


def carry(value: Any) -> dict[str, Any]:
    """The keyword of the mark for the next step of the status path.

    *value* is an :class:`ApprovalAsk` or :data:`CLEAR` (the read step to
    the ask), or a decided verdict (the ask to the writer). Each gives ``{}``
    when the flag is off, so the call keeps its old arguments.
    """
    if isinstance(value, ApprovalAsk) or value is CLEAR:
        return {KEYWORD: value}
    if isinstance(value, Verdict):
        return {KEYWORD: value.approval}
    return {}


def match_carry(match: dict[str, Any] | None) -> dict[str, Any]:
    """The keyword of the mark that the determined match of the resolver
    holds (``replyzero._determined_matches``), or ``{}``."""
    if match and MATCH_KEY in match:
        return {KEYWORD: match[MATCH_KEY]}
    return {}


# ── The Approval quick filter of Email (APR-4, §26.4 items 5 to 7) ──────────

#: The RECEIVED mail of a marked Needs Reply thread, over ``em``. The one
#: place that names the read of the mark for a mail list. The list (``GET
#: /email/messages``) and the search (``GET /email/search``) add it for
#: ``approval=true``, and :func:`facet_sql` counts it. A mark on a thread with
#: another status shows nowhere (§26.3 item 5). It reads the primary key of
#: ``email_thread_status``. The guard of ``core.UNCATEGORIZED_SQL``
#: (``NOT_OUTBOUND_SQL``) leaves out sent, drafts and outbox. The facets of
#: "all" leave out sent mail and the search of "all" keeps it, so with the
#: guard the count equals the list total in each folder (APR-4 review 3).
MARKED_MAIL_SQL = (
    f"({NOT_OUTBOUND_SQL} AND "
    "EXISTS (SELECT 1 FROM email_thread_status apr"
    " WHERE apr.account_id = em.account_id AND apr.thread_id = em.thread_id"
    " AND apr.status = 'NEEDS_REPLY' AND apr.approval_ask IS TRUE))"
)

#: The clause of ``approval=true`` for an org that the flag does not list.
#: The rule is EMPTY: the read gives no mail. So the parameter never widens
#: the answer, and a typed ``is:approval`` pill never shows mail that it
#: does not filter. An old mark of a switched-off org stays hidden (§26.5).
NO_MAIL_SQL = "FALSE"


def filter_clause() -> str:
    """The clause of ``approval=true`` for the bound org: the marked mail
    while the flag lists the org, else :data:`NO_MAIL_SQL`. A read with no
    ``approval`` parameter never calls it, so its statement stays main's."""
    return MARKED_MAIL_SQL if approval_ask_on() else NO_MAIL_SQL


def facet_sql(where_sql: str) -> str:
    """The count of the facet ``approval_mark``: the MAIL of the marked Needs
    Reply threads in the view of the facets. It counts mails, as each other
    count of the facets does, so it equals the total of the list that the
    chip opens. *where_sql* is the predicate of the view over ``em`` and
    ``ea``, the same one that the other counts read. The caller runs it only
    while the flag lists the org, so the facets of every other org stay
    main's."""
    return (
        "SELECT COUNT(*) FROM email_messages em"
        " JOIN email_accounts ea ON em.account_id = ea.id"
        f" WHERE {where_sql} AND {MARKED_MAIL_SQL}"
    )


#: The key of the count in the facets answer. A top-level key, never a key
#: of ``labels``, so no rule label can take it, and the chip of a rule label
#: "Approval" stays (the APR-4 review, P2).
FACET_KEY = "approval_mark"


def write_mark(mark: dict[str, Any]) -> dict[str, Any]:
    """The keyword of the mark for a status write (APR-2 fix round 3).

    *mark* is :func:`carry` of a decided verdict, or :func:`match_carry` of
    the chosen match, or ``{}`` when no decided status holds a mark. With the
    flag off it gives ``{}``, so the write is the old one, byte for byte.
    With the flag on it gives *mark*, or the mark None. The writer then
    writes NULL, so no older TRUE stays on a row that a rule match, a
    fallback, a self-only thread or a forced AWAITING wrote. It reads the
    flag once, and it reads no row.

    ⚠️ With the flag off, no write names the column, so a mark that a write
    stored while the flag was on stays on the row. Before the flag goes on
    again for that org, clear the column of the org (§26.5, APR-5).
    """
    if not approval_ask_on():
        return {}
    return mark or {KEYWORD: None}
