"""GET /shell/needs — the one feed of "what needs me" (NS-3 slice A).

Spec: ``project-docs/specs/navigation_shell.md`` §7.2, §4.5 and ticket NS-3,
done-when 2 to 4. The bell and My Day's "Needs you" card read this one feed.

The pattern is ``search.py``'s, on the same router:

* **No new data path.** Each provider calls its app's OWN authorized
  function on this request's member. No provider writes SQL, opens a
  connection or builds a visibility predicate (§5.2 rules 6 and 7).
* **The app's feature gate, again, here.** Each app checks its feature on its
  ROUTER, so a direct call skips that check. Every provider checks
  ``feature:<app>`` first. A member without the app gets no row from it, and
  its source reads ``absent``. Fence: ``tests/unit/test_shell_needs.py``.
* **One app at a time, with a time limit.** The providers run one after
  another (the pool budget is small). A provider that fails, refuses or runs
  out of time is left out, and its source reads ``failed``. It never fails
  the feed.

The four providers, and the function each one calls:

=========  ====================  ==========================================
Source     Feature               Function
=========  ====================  ==========================================
tasks      ``feature:projects``  ``projects.personal.my_due_tasks``: one
                                 bounded read of the lens, due today and
                                 overdue, the oldest deadline first.
approvals  ``feature:approvals`` ``action_broker.read_pending``: the queue
           and an org admin      of the bound tenant, the longest wait
                                 first, 50 rows at most (NS-3 slice C).
projects   ``feature:projects``  ``projects.notifications.list_notifications``,
                                 unread only.
email      ``feature:email``     ``email.transport.accounts.feed_mailboxes``,
                                 then ``email.digest.needs_reply_threads``
                                 for each mailbox, the longest wait first,
                                 and ``needs_reply_count`` for a mailbox
                                 whose list reached the cap.
=========  ====================  ==========================================

⚠️ **Only an org admin gets approval rows** (owner decision, 2026-10-10).
The router of ``routes/actions.py`` demands ``feature:approvals`` and
``ADMIN_PERMISSION`` (AP-BUG-2). The feature gate alone was too wide:
migration 207 grants ``feature:*`` to ``member`` and ``manager`` in every
org. ``ADMIN_PERMISSION`` is the admin test of ``routes/shell/intent.py``,
and ``GET /auth/me`` reports it as ``is_admin``. The provider asks for it too.
Any other member keeps the nav row of the Approvals app, and sees no queue.
Their feed holds only their own work. ``pending_actions`` has
no approver column. A finer Approver role is a later option.

``GET /actions/pending`` also demands ``require_internal_auth``. That check is
the transport: the BFF sends the internal token on every call, and on this
call too. The broker binds the tenant itself (H-201).

⚠️ **The feed reads ``read_pending``, not ``list_pending``.** ``list_pending``
answers ``[]`` when the database fails, so the source would read a false
``ok``. ``read_pending`` raises, so the source reads ``failed``. It is also
bounded: 50 rows, the oldest first.

⚠️ **Approvals never push the member's own work out of the feed.** An
approval takes only the room that the other rows leave inside ``limit``
(``YIELDING_KINDS``). The approvals provider also runs LAST, so a slow sync
pool cannot spend the time budget of the member's own sources.

⚠️ **An approval row has no act.** Approving runs an outward write: a mail, a
CRM push, a broadcast. The member reads the proposal in Approvals first, so
My Day never approves in one click.

⚠️ **My Tasks needs ``feature:projects``, not ``feature:tasks``.** The lens
routes live on the Projects router, and that router demands ``projects``.
The ``tasks`` feature only shows the pane.

⚠️ **A Someday or Reference task is left out, even with a due date.** The
lens read leaves it out (``personal.ACTIONABLE_CLAUSE``), and the provider
checks the row's ``disposition`` again (``HIDDEN_DISPOSITIONS``). A WAITING
task stays.

⚠️ **A separate mailbox is left out** (D-EM-30). The feed reads more than one
mailbox, and a mailbox that the member keeps separate leaves every such read.

⚠️ **The email rows are the digest's live threads.** ``needs_reply_threads``
reads the rows that the email app's Needs-reply count counts
(``digest._LIVE_THREAD``). So a thread whose last message is in trash, junk
or the archive, or is snoozed, stays out. Snooze is the member's "not now",
and archive is "dealt with", as in Reply Zero. The read starts no backfill.

⚠️ **One mailbox that fails costs only its own rows.** Each mailbox has its
own time limit. The source reads ``failed`` only when every mailbox failed.

**Where each row opens** (``href``), and the app code it copies:

* a task: ``/projects?task=<task id>``, the deep link that Projects reads
  (``app/projects/lib/card.ts`` ``taskDeepLink``). The command bar's Find
  tier and ``app/tasks/lib/searchHit.ts`` link a task the same way.
* a notification: ``/projects?task=<task id>``, the bell's own link
  (``app/projects/lib/notifications.ts`` ``linkTo``).
* an email: ``/email?email=<message id>&account=<account id>``
  (``app/email/lib/emailLink.ts`` ``emailLink``).
* an approval: ``/approvals``. The row opens the queue, because nothing
  in the bell changes (``my_day_feed.md`` §4.4). The feed's approval card
  opens the one proposal, ``/approvals?action=<id>`` (``approval_href``,
  MD-3a).

**The one-click acts** (``act``), each through the OWNING app's route:

* ``done``: ``POST /projects/tasks/{act_ref}/complete``. My Tasks completes a
  task through it (``app/tasks/lib/lens.ts``).
* ``read``: ``POST /projects/notifications/read`` with
  ``{"ids": [act_ref]}``. The Projects bell marks a row read through it
  (``app/projects/lib/api.ts`` ``notificationsApi.markRead``).

An email row has no act. A reply needs the app. An approval row has no act
either, for the reason above.

The answer is plain words: a row says what it is, where it opens, and
nothing else. An id travels only inside ``id``, ``href`` and ``act_ref``.

**One registry, two views** (``my_day_feed.md`` §4.4, WS-58 MD-1a).
``REGISTRY`` holds every provider once. Each entry names its source, its
features, the admin test, the kinds it gives, and whether it serves the
needs view. ``PROVIDERS`` is the needs subset, in the order above, and
``GET /shell/needs`` runs only that subset. ``GET /shell/feed``
(``feed.py``) runs the same subset first, on the same budget, and then the
feed-only providers. A provider gives its needs rows AND a thunk for its
feed signals. The needs route never calls the thunk, so the needs answer
runs no feed code. Fence: ``tests/unit/test_shell_feed.py::TestOneRegistry``.

**Handled** (``my_day_feed.md`` MD-2c). The tasks, email and approvals
entries also carry a ``handled`` read: what the app closed for the member
since an instant, through a new function in the app that owns the table.
Only the feed calls it (``handled.py``). ``closed_by`` is the ``by`` table.

**The seam of the new sources** (``my_day_feed.md`` §5.8 items 1, 3, 4 and
6, WS-58 MD-3b). Four rules, each for the feed-only providers that MD-3 adds:

* A provider with ``gated=True`` runs only when its source id is in
  ``MY_DAY_PROVIDERS``. :func:`listed_sources` is the one reader, and
  :func:`feed_only_providers` applies it. A source that is not listed has no
  entry in ``sources``. So with the list empty, the feed answer is the same
  as before MD-3b. The Calendar provider is not gated.
* The feed-only providers run two at a time at most (``run_providers`` with
  ``slots``), so a feed read holds two pool connections at most for them.
  Each one's time limit starts when it takes its slot, so a slow one fails
  alone. A ceiling from the start fails each provider that is still queued
  or running. The needs providers still run one after another.
* ``source_app`` names the app of each source, for ``source_apps`` in the
  feed answer. The client maps a failed or capped source to its app.
* A provider raises :class:`SourceAbsent` for a refusal that is not a
  failure: CRM off, CRM access refused, no People row. Its source reads
  ``absent``. The read cache keeps such an answer, and keeps no answer with a
  ``failed`` source.
* ``Provider.permission`` names one more grant, such as
  ``admin:members:read``. A member without it gets the source ``absent``, and
  the provider never runs.

Fences: ``tests/unit/test_shell_feed.py`` (``TestTheAnswerBeforeMD3b``,
``TestTheProviderList``, ``TestTheFeedOnlyGather``, ``TestSourceAbsent`` and
``TestThePermissionGate``).
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

from acb_auth import UserContext, agent_oauth, get_current_user
from acb_common.brand import branded
from acb_common.priority import task_cell
from fastapi import Depends, HTTPException
from gateway.routes.projects.personal import NOT_NOW_DISPOSITIONS
from gateway.routes.shell.intent import ADMIN_PERMISSION
from gateway.routes.shell.search import router

logger = logging.getLogger(__name__)

#: Rows per source, so one app cannot fill the feed.
PER_APP = 15
#: Rows per source while one item is looked up (NDG-3).
PER_APP_LOOKUP = 500
_LOOKUP: ContextVar[bool] = ContextVar("shell_needs_lookup", default=False)


def per_app() -> int:
    """The row cap of a source: :data:`PER_APP`, or the wide cap inside
    :func:`item_lookup`. Each provider reads it here, so the lookup of one
    item reads past the first 15 rows with the same code."""
    return PER_APP_LOOKUP if _LOOKUP.get() else PER_APP


@contextmanager
def item_lookup() -> Iterator[None]:
    """Widen :func:`per_app` for this task and the tasks that it starts."""
    token = _LOOKUP.set(True)
    try:
        yield
    finally:
        _LOOKUP.reset(token)


#: The feed's default length, and its ceiling.
DEFAULT_LIMIT = 30
MAX_LIMIT = 50
#: Seconds one provider may take. The email provider makes one read per
#: mailbox, so this is wider than search's.
PROVIDER_TIMEOUT_S = 2.0
#: Seconds one mailbox may take inside the email provider.
MAILBOX_TIMEOUT_S = 1.0
#: Seconds for the whole answer, all providers together. Each provider gets
#: what is left, the rule of ``search.TOTAL_BUDGET_S``.
TOTAL_BUDGET_S = 4.0
#: The lens dispositions that never reach the feed, even with a due date:
#: SOMEDAY ("not now") and REFERENCE (information, not an action). WAITING
#: stays, because an overdue waiting-for is a cue to chase someone.
#: ⚠️ The Projects lens OWNS this set (``personal.NOT_NOW_DISPOSITIONS``).
#: ``my_due_tasks`` leaves these out in its SQL, and the provider checks the
#: effective ``disposition`` of each row again, so a change to the lens can
#: only narrow the feed.
HIDDEN_DISPOSITIONS = frozenset(NOT_NOW_DISPOSITIONS)

#: The order of the feed, by kind (§7.2 contract). An approval comes right
#: after an overdue task, because an agent's work waits on it.
KIND_ORDER = {
    # WS-66 RX-7: a reminder that fired and waits on the member sorts FIRST,
    # as the bell draws it (`myDay.ts` `FIRED_FIRST`). The cut to `size` keeps
    # the first rows, so a fired reminder must not sit behind 30 other rows.
    "reminder_due": 0, "reminder_check": 1,
    # AO-2 (customer_console.md §6A.17b): an AI vendor that runs out stops the
    # chat for every member, so its alert comes before the admin's own work.
    # The source gives one row for each vendor at most, so it cannot fill the
    # cut. Only the admins of the operator org ever get it.
    "provider_alert": 2,
    "overdue": 3,
    # STU-E9c-1 (ai_studio_rows/E9c.md): a Studio record whose timer ends soon,
    # for the member that its person field names. It comes right after an
    # overdue task, the oldest due first, and it is not a yielding kind.
    "timer_soon": 4,
    "approval": 5,
    # WS-STU I8b-1b (ai_studio.md §8.2): a member asks an admin to connect a
    # provider. It sits beside the approvals, the other admin queue.
    "connection_ask": 6,
    # WS-STU I10a-2b (ai_studio_rows/I10a.md): an org connection that a live
    # org install names broke. It comes right after the asks, the oldest
    # first, and it is not a yielding kind: a broken app is the member's own work.
    "connection_broken": 7,
    # LCJ-5 (integrations_console.md §3.11.5): a connection of the org that
    # needs an admin, such as a Tally computer that needs a new code. It comes
    # from the `integrations` source, after the broken rows, the oldest first.
    "connection_attention": 8,
    # CSY-12 (chat_connected_systems.md §3.6): an MCP server that stopped
    # answering the chat, for the admin who connected it. It comes right after
    # the connection rows, the oldest first, and it is not a yielding kind.
    "server_down": 9,
    "due_today": 10, "notification": 11,
    # CRM-FORMS S8 (crm_conversational.md "S8 build notes"): a lead, contact
    # or deal that holds an open form task of the member. It comes after
    # `notification` and before `needs_reply`, the newest first.
    "form_record": 12,
    # WN-6 (proactive_reach.md §20.7): an admin invites the member to link
    # WhatsApp. One row at most, after the member's own work of the day.
    "whatsapp_invite": 13,
    "needs_reply": 14,
    # WS-66 RM-2b (calendar_events_reminders.md §5.6): a reminder that Metorite
    # stopped checking is the last of the needs kinds.
    "reminder_unconfirmed": 15}
#: The kinds that take only the room the member's own rows leave inside the
#: limit. An admin's approvals and connection asks must never push out their
#: own work.
YIELDING_KINDS = frozenset({"approval", "connection_ask", "connection_attention"})
#: The id prefix of the member's own dead sign-in (OB-16a). It shares the kind
#: ``connection_attention`` with an admin's row, but it never yields: it is the
#: member's own work, and no other person can do it.
OWN_ACCOUNT = "own_account:"
#: Within a kind: True is newest first, False is oldest first.
NEWEST_FIRST = {"overdue": False, "approval": False, "due_today": False,
                "notification": True, "needs_reply": False,
                "reminder_due": False, "reminder_check": False,
                "reminder_unconfirmed": False, "provider_alert": True,
                "connection_ask": False, "timer_soon": False,
                "connection_broken": False, "form_record": True,
                "connection_attention": False, "server_down": False,
                "whatsapp_invite": True}

Item = dict[str, Any]
Act = dict[str, Any]


@dataclass(frozen=True)
class Signal:
    """One fact about one entity, for the feed (``my_day_feed.md`` §4.1).

    ``signal_id`` is the identity of the ENTITY, never of the kind:
    ``tasks:<task id>``, ``email:<account id>:<thread id>``,
    ``approvals:<id>`` or ``calendar:<local date>``. So two kinds about one
    task share one id, and the feed folds them into one card (§4.5).
    ``facts`` holds typed values only. The feed's templates and its rank
    read nothing else. Each time is an aware ISO text, or None.
    """

    signal_id: str
    app: str
    kind: str
    entity: dict[str, Any]
    title: str
    facts: dict[str, Any]
    href: str
    acts: tuple[Act, ...]
    at: str | None = None
    urgent_at: str | None = None
    expires_at: str | None = None
    #: The id of the source that gave the signal (MD-3c, ``my_day_feed.md``
    #: §5.9 item 1). The feed tags each signal after its provider ran, so a
    #: provider leaves it None. The card copies the source of its main
    #: signal, for the carry of a failed source.
    source: str | None = None


def tap(act_id: str, label: str, act: str, act_ref: str,
        act_refs: list[str] | None = None) -> Act:
    """An act that runs in the card (§11.1). In MD-1 only ``done`` and
    ``read`` are taps, and each runs through its owning app's route.
    ``act_refs`` names every id the act covers, ``act_ref`` first: a task's
    ``read`` marks each of its unread notifications read (§14.1a)."""
    out: Act = {"id": act_id, "label": label, "class": "A", "way": "tap",
                "act": act, "act_ref": act_ref}
    if act_refs is not None:
        out["act_refs"] = list(act_refs)
    return out


def link(act_id: str, label: str, href: str, cls: str = "A") -> Act:
    """An act that opens the owning app (§11.1, way ``open``). Every A* act
    is a link until MD-8."""
    return {"id": act_id, "label": label, "class": cls, "way": "open", "href": href}


@dataclass(frozen=True)
class Found:
    """What one provider found: its rows, and how many need the member.

    ``total`` is the true count when the app's read already knows it (the
    Projects bell's unread count, a mailbox's Needs-reply count). Else it is
    the rows found. ``capped`` says that ``total`` is a floor: the read
    stopped at ``PER_APP``, so the source holds ``total`` OR MORE. The
    sidebar then prints "15+" (``navigation_shell.md`` §3.2c).

    ``signals`` builds the feed signals from the same rows. Only the feed
    calls it, so a needs answer runs no feed code. ``zone`` is the member's
    zone when the app's read reports it.

    ``next_edge`` is the next instant at which the clock changes what the
    provider gives, beyond the times its signals carry: an aware ISO text, or
    None. The Calendar provider sets it to the next block start of today
    minus 30 minutes, for a block outside the window of ``block_soon``. The
    feed's read cache reads it (``my_day_feed.md`` §8.4 item 2, MD-5a).

    ``partial`` is True when a read of one row failed, so a card may be
    missing (WAIT-1a). The read cache does not keep that answer, and Reach
    plans nothing from it. The cards that the source did find still show.
    """

    rows: list[Item]
    total: int
    capped: bool
    signals: Callable[[], list[Signal]] | None = None
    zone: str | None = None
    next_edge: str | None = None
    partial: bool = False


class SourceAbsent(Exception):
    """A provider's refusal that is NOT a failure (``my_day_feed.md`` §5.8
    item 4): CRM off, CRM access refused, or no People row. The run reads
    the source as ``absent``, as for a member who does not hold the app. So
    the read cache keeps the answer, which it never does for ``failed``."""


def _now() -> datetime:
    """The one clock of the feed: it splits an overdue task from one due today.

    A test freezes THIS, so the rows it builds and the split agree
    (``test_shell_needs.py`` ``TestTheClock``). It is an instant, so it has
    no zone. The member's zone sets only the read's bound, in ``my_due_tasks``.
    """
    return datetime.now(UTC)


def _instant(value: Any) -> datetime | None:
    """A stored time as an aware datetime, or None. A naive one is UTC.

    A time at the end of the calendar, such as a due date in the year 9999,
    counts as the nearer instant of ``due_day.inside``. Without that, one such
    row stops the whole feed, because its local date does not exist."""
    from gateway.routes.projects.due_day import inside

    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        at = value
    else:
        try:
            at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return inside(at)


def _iso(value: Any) -> str | None:
    at = _instant(value)
    return at.isoformat() if at is not None else None


def _item(*, id: str, app: str, kind: str, title: Any, detail: Any, href: str,
          at: Any, act: str | None = None, act_ref: str | None = None) -> Item:
    return {
        "id": id, "app": app, "kind": kind,
        "title": str(title or "").strip() or "(untitled)",
        "detail": (str(detail).strip() or None) if detail else None,
        "href": href, "at": _iso(at), "act": act, "act_ref": act_ref,
    }


# ── My Tasks: due today and overdue, through the lens ───────────────────────


def local_today(answer: dict[str, Any]) -> date:
    """The member's own date of a due read (``personal.my_due_rows``). A read
    with no date reads the clock in its zone."""
    from gateway.routes.projects.due_day import local_date

    try:
        return date.fromisoformat(str(answer.get("today")))
    except ValueError:
        return local_date(answer.get("timezone"), _now())


def due_kind(task: dict[str, Any], zone: Any, today: date) -> str | None:
    """The kind of one row of the due read: ``overdue``, ``due_today``, or
    None for a row that makes no card. ``due_day.is_overdue`` is the one rule,
    so My Day, the WhatsApp views and the morning push split the rows in one
    way. A task due today stays ``due_today`` until that day ends in the
    member's zone, whatever hour the row holds."""
    from gateway.routes.projects.due_day import is_overdue

    due = _instant(task.get("due_at"))
    if due is None or task.get("completed_at"):
        return None
    if task.get("disposition") in HIDDEN_DISPOSITIONS:
        return None  # Someday is "not now", see HIDDEN_DISPOSITIONS
    # The read holds nothing due after the member's today.
    return "overdue" if is_overdue(due, zone, today) else "due_today"


async def _tasks(user: UserContext) -> Found:
    from gateway.routes.projects.personal import my_due_tasks

    # One bounded read: due before the member's tomorrow, in the member's
    # zone, the oldest deadline first, at most PER_APP rows.
    answer = await my_due_tasks(user, limit=per_app())
    found = answer.get("rows") or []
    today = local_today(answer)

    overdue: list[Item] = []
    due_today: list[Item] = []
    kept: list[tuple[str, dict[str, Any]]] = []
    for task in found:
        kind = due_kind(task, answer.get("timezone"), today)
        if kind is None:
            continue
        bucket = overdue if kind == "overdue" else due_today
        task_id = str(task["id"])
        kept.append((kind, task))
        bucket.append(_item(
            id=f"tasks:{task_id}", app="tasks", kind=kind,
            title=task.get("title"), detail=task.get("project_name"),
            href=f"/projects?task={quote(task_id)}", at=_instant(task.get("due_at")),
            act="done", act_ref=task_id,
        ))
    rows = (_sort(overdue) + _sort(due_today))[:per_app()]
    zone = answer.get("timezone")

    # "Block time" opens the Calendar pane, which needs `feature:tasks`.
    # The lens read needs only `feature:projects`, so check it here.
    calendar = user.has_permission("feature:tasks")

    def signals() -> list[Signal]:
        return _task_signals(kept, zone, answer.get("today"), calendar=calendar)

    # The lens read stops at PER_APP and runs no count, so a full read is a
    # floor: the member has this many due tasks or more.
    return Found(rows, len(rows), capped=len(found) >= per_app(),
                 signals=signals, zone=zone)


def task_href(task_id: str) -> str:
    """The task deep link (``app/projects/lib/card.ts`` ``taskDeepLink``)."""
    return f"/projects?task={quote(task_id)}"


def day_href(day: date, at: datetime | None = None) -> str:
    """The Calendar's link to one day, and to a time on it (MD-3a, §5.8 item
    9): ``/calendar?date=YYYY-MM-DD&at=HH:MM``. ``at`` is a local time, so
    the caller converts it to the member's zone first. The page reads the two
    names back in ``app/calendar/lib/calendarLink.ts``."""
    href = f"/calendar?date={day.isoformat()}"
    return href if at is None else f"{href}&at={at.hour:02d}:{at.minute:02d}"


def approval_href(action_id: str) -> str:
    """The link to one proposal in the queue (MD-3a, ``my_day_feed.md`` §5.8
    item 9). The page reads the name back in ``app/approvals/lib/
    approvalLink.ts``. Only the feed's signal uses it: the needs row keeps
    ``/approvals``."""
    return f"/approvals?action={quote(action_id, safe='')}"


def task_entity(task_id: str, title: Any) -> dict[str, Any]:
    return {"type": "task", "id": task_id, "label": str(title or "").strip() or "(untitled)"}


def _task_signals(kept: list[tuple[str, dict[str, Any]]], zone: Any,
                  today: Any, *, calendar: bool) -> list[Signal]:
    """The feed signals of the due rows: one for each task, keyed on it.

    ``calendar`` says that the member holds the Calendar pane
    (``feature:tasks``). Without it, no act links to the Calendar. With it,
    "Block time" opens the member's today (``day_href``).

    ``days_late`` counts the member's own dates, in the zone the lens read
    reports. ``priority`` is the D78 level, from the one server matrix
    (``acb_common.priority.task_cell``), and the old-path weight reads it.
    """
    # ``state`` imports this module, so the import waits for the call.
    from gateway.routes.shell.state import zone_of

    tz = zone_of(zone)  # an unknown zone reads as UTC, as the lens does
    try:
        local_today = date.fromisoformat(str(today))
    except ValueError:
        local_today = _now().astimezone(tz).date()
    out: list[Signal] = []
    for kind, task in kept[:per_app()]:
        task_id = str(task["id"])
        due = _instant(task.get("due_at"))
        facts: dict[str, Any] = {
            "due_at": _iso(due),
            "priority": task_cell(task),
            "project": task.get("project_name"),
        }
        acts: list[Act] = [tap("done", "Done", "done", task_id)]
        if kind == "overdue":
            late = (local_today - due.astimezone(tz).date()).days if due else 0
            facts["days_late"] = max(0, late)
            acts.append(link("move-tomorrow", "Move to tomorrow", task_href(task_id)))
        elif calendar:
            # "Find time today": the Calendar's day view on the member's
            # today (MD-3a review), never a bare `/calendar`.
            acts.append(link("block-time", "Block time", day_href(local_today)))
        out.append(Signal(
            signal_id=f"tasks:{task_id}", app="tasks", kind=kind,
            entity=task_entity(task_id, task.get("title")),
            title=task_entity(task_id, task.get("title"))["label"],
            # A date has no hour, so a task due today has no urgent time: no
            # lift into Now, and no points by the clock. An overdue task has
            # passed by definition (RX-5).
            facts=facts, href=task_href(task_id), acts=tuple(acts),
            at=_iso(due), urgent_at=_iso(due) if kind == "overdue" else None,
        ))
    return out


async def _tasks_handled(user: UserContext, since: datetime) -> list[Closed]:
    """My Tasks' Handled read: the lens tasks closed since ``since``, each
    with who closed it (``personal.my_completed_since``)."""
    from gateway.routes.projects.personal import my_completed_since

    answer = await my_completed_since(user, since, limit=per_app())
    out: list[Closed] = []
    for row in answer.get("rows") or []:
        task_id = str(row["id"])
        out.append(Closed(
            key=f"tasks:{task_id}", app="tasks",
            title=task_entity(task_id, row.get("title"))["label"],
            href=task_href(task_id), by=closed_by(row.get("closed_by"), user.email or ""),
            at=_iso(row.get("completed_at")),
        ))
    return out


# ── Projects: unread notifications, through the bell's read ─────────────────

#: The bell's verbs (`app/projects/lib/notifications.ts` `VERB`).
#: `agent_question` is the question an outside agent asks (WS-55 EA-12a,
#: external_agent_access.md §12.1). Fence: every kind of
#: `NOTIFICATION_KINDS` has a verb (`tests/unit/test_agent_runs_r8.py`).
_VERB = {"assigned": "assigned you", "mention": "mentioned you on",
         "comment": "commented on", "nudge": "nudged you about",
         "agent_question": "asked you about",
         # WS-ALN ALN-2a. A decision is not in KIND_ORDER: that registry is
         # for the needs kinds. ALN-2b gives it to My Day as a feed-only kind
         # (`_decisions` below), and the bell shows this verb for its row.
         "decision": "asked you to decide on",
         # SW-18c. The reviewer of agent work hears that a wait started.
         "agent_review": "asked you to review its work on"}


def _who(actor: Any) -> str:
    """The bell's ``actorLabel``: an address's local part, an agent's name."""
    raw = str(actor or "").strip()
    if not raw:
        return "Somebody"
    if raw.startswith("agent:"):
        return raw[len("agent:"):] or raw
    # An outside agent's client stamp, `mcp:<slug>` (EA-12a): the client's
    # name, as the Projects UI draws it ("Claude Code").
    if raw.startswith("mcp:"):
        return client_name(raw)
    return raw.split("@")[0] or raw


#: Who asked a decision that no member asked, by its source. The My Day card
#: and "Waiting" (``waiting.py``) read this one map, so neither shows a raw
#: ``system:...`` actor. ``channel`` is FO-43c-2a.
DECISION_SOURCE_WORDS: dict[str, str] = {
    "align": "The alignment check",
    "auto": "An unattended run",
    "channel": "A team channel",
}


def decision_asker(row: Any) -> str:
    """Who asked the decision *row*, in words: the directory name, the local
    part of a member's address, or the words of its source."""
    name = row.get("asked_by_name")
    if name:
        return str(name)
    asked_by = str(row.get("asked_by") or "")
    if "@" in asked_by:
        return _who(asked_by)
    return DECISION_SOURCE_WORDS.get(str(row.get("source") or ""), _who(asked_by))


def client_name(via: Any) -> str:
    """``mcp:claude.ai:claude-code`` → "Claude Code", as ``clientName`` in
    ``agentRuns.ts`` reads it. An empty value reads "Agent".

    WS-55 EA-13a (spec §12.2 item 1): the ONE label map is
    ``acb_auth.agent_oauth.CLIENT_LABELS``, and this reads it. The table that
    lived here is gone, so the bell and the Projects UI cannot drift.
    """
    return agent_oauth.client_label(str(via or ""))


def closed_by(actor: Any, member: str) -> dict[str, str | None]:
    """The ``by`` of a Handled entry (``my_day_feed.md`` MD-2c, the ``by``
    table), from ``created_by`` or ``reviewed_by``.

    * The member's own address is ``you``.
    * Another address is ``person``, named by its local part, as ``_who``
      names it.
    * ``agent:<name>`` is ``agent``, named by the agent's name.
    * Every other value is ``system``: ``system``, ``system:sync``,
      ``system:workflow:<id>``, ``operator``, or nothing.

    An email rule has no actor value. Its read writes ``rules`` itself. The
    client writes the words ("You", "Ravi", "Metorite").
    """
    raw = str(actor or "").strip()
    if raw.startswith("agent:") and raw[len("agent:"):]:
        return {"kind": "agent", "name": raw[len("agent:"):]}
    if "@" in raw:
        if raw.lower() == str(member or "").strip().lower():
            return {"kind": "you", "name": None}
        return {"kind": "person", "name": _who(raw)}
    return {"kind": "system", "name": None}


#: The ``by`` of a row that an email rule closed (the ``by`` table).
BY_RULES: dict[str, str | None] = {"kind": "rules", "name": None}


@dataclass(frozen=True)
class Closed:
    """One thing that an app closed for the member (``my_day_feed.md``
    MD-2c). ``key`` is the entity, so the Handled group keeps one entry for
    each. :meth:`entry` is the shape of the answer, and ``key`` is not in it."""

    key: str
    app: str
    title: str
    href: str
    by: dict[str, str | None]
    at: str | None

    def entry(self) -> dict[str, Any]:
        return {"app": self.app, "title": self.title, "href": self.href,
                "by": dict(self.by), "at": self.at}


def _sentence(row: dict[str, Any]) -> str:
    title = str(row.get("task_title") or "").strip() or "a task"
    task = f"#{row['task_number']} {title}" if row.get("task_number") else title
    verb = _VERB.get(str(row.get("kind") or ""), "updated")
    return f"{row.get('actor_name') or _who(row.get('actor'))} {verb} {task}"


async def _projects(user: UserContext) -> Found:
    from gateway.routes.projects.core import Page
    from gateway.routes.projects.notifications import list_notifications

    answer = await list_notifications(
        unread_only=True, page=Page(page=1, page_size=per_app()), user=user,
    )
    out = []
    for row in (answer.get("rows") or [])[:per_app()]:
        note_id, task_id = str(row["id"]), str(row["task_id"])
        out.append(_item(
            id=f"projects:{note_id}", app="projects", kind="notification",
            title=_sentence(row), detail=row.get("excerpt"),
            href=f"/projects?task={quote(task_id)}", at=row.get("created_at"),
            act="read", act_ref=note_id,
        ))
    rows = _sort(out)[:per_app()]
    notes = list((answer.get("rows") or [])[:per_app()])

    def signals() -> list[Signal]:
        return _note_signals(notes)

    # The bell's read counts the unread rows already, with the same
    # visibility clause, so the true number costs no query of our own.
    unread = (answer.get("unread") or {}).get("total")
    if isinstance(unread, int) and not isinstance(unread, bool):
        return Found(rows, max(unread, len(rows)), capped=False, signals=signals)
    return Found(rows, len(rows), capped=len(answer.get("rows") or []) >= per_app(),
                 signals=signals)


#: The notification kinds that ask the member for something. One of them
#: sets the card's reason over a ``comment`` (§4.3, §14.1a).
#: `agent_question` asks the member to answer an agent (EA-12a, §12.1).
#: `decision` asks the member to decide (WS-ALN ALN-2b, project_alignment.md
#: §3.2): the card needs an answer, so it is a "needs you" card.
#: `agent_review` asks the reviewer, or the nearest lead, to approve agent
#: work or to ask for changes (SW-18c and SW-18d, agent_coordination.md). A
#: later `comment` on the task must not hide it.
ASKING_NOTIFICATIONS = frozenset({
    "assigned", "mention", "nudge", "agent_question", "decision", "agent_review",
})


def _note_signals(notes: list[dict[str, Any]]) -> list[Signal]:
    """The feed signals of the unread notifications: ONE for each task.

    ⚠️ **In the feed a notification keys on its TASK**, ``tasks:<task id>``,
    so it folds into the task's one card (``my_day_feed.md`` §4.1). The
    needs view keeps one row for each, ``projects:<notification id>``.

    ⚠️ **A task's unread notifications are one signal, with one ``read``
    act** (§14.1a). ``act_refs`` lists every unread id on the task, the
    newest first, and ``act_ref`` is the first of them. The reason is the
    newest ASKING notification (:data:`ASKING_NOTIFICATIONS`) when there is one,
    else the newest one. So a later comment never hides an earlier mention,
    and the mention never stays unread behind it (review round 1, P1).
    """
    def stamp(row: dict[str, Any]) -> datetime:
        return _instant(row.get("created_at")) or datetime.min.replace(tzinfo=UTC)

    by_task: dict[str, list[dict[str, Any]]] = {}
    for row in sorted(notes, key=stamp, reverse=True):
        by_task.setdefault(str(row["task_id"]), []).append(row)
    out: list[Signal] = []
    for task_id, rows in by_task.items():
        ids = [str(r["id"]) for r in rows]
        asking = [r for r in rows if str(r.get("kind") or "") in ASKING_NOTIFICATIONS]
        reason = (asking or rows)[0]
        entity = task_entity(task_id, reason.get("task_title"))
        out.append(Signal(
            signal_id=f"tasks:{task_id}", app="projects", kind="notification",
            entity=entity, title=entity["label"],
            facts={"notification": str(reason.get("kind") or ""),
                   # Task 1574: the directory name, as the task panel shows it.
                   "who": reason.get("actor_name") or _who(reason.get("actor")),
                   "excerpt": reason.get("excerpt"),
                   "at": _iso(reason.get("created_at")), "note_ids": ids,
                   "unread": len(ids),
                   # The newest note, which may not be the reason. The state
                   # join reads it to tell another person's note from the
                   # member's own act (my_day_feed.md §6.8, MD-2a).
                   "last_note_at": _iso(rows[0].get("created_at"))},
            href=task_href(task_id),
            acts=(tap("read", "Mark read", "read", ids[0], act_refs=ids),
                  link("open", "Open", task_href(task_id))),
            at=_iso(rows[0].get("created_at")),
        ))
    return out


# ── Email: needs reply, for each mailbox the member owns ────────────────────


def _email_href(message_id: str, account_id: str) -> str:
    """``emailLink`` in ``app/email/lib/emailLink.ts``, the same two names."""
    return "/email?" + urlencode({"email": message_id.lower(), "account": account_id.lower()})


def _in_all_inboxes(row: dict[str, Any]) -> bool:
    """Whether the feed reads this mailbox. A mailbox that the member keeps
    separate leaves every read of more than one mailbox (D-EM-30). The needs
    rows and the Handled rows apply this one rule."""
    return bool(row.get("in_all_inboxes", True))


async def _email(user: UserContext) -> Found:
    from gateway.routes.email.digest import needs_reply_count, needs_reply_threads
    from gateway.routes.email.transport.accounts import feed_mailboxes

    # The light read: the ids and the pool flag, and no unread count.
    accounts = await feed_mailboxes(user)
    out: list[Item] = []
    #: The last message of each thread, by row id: the state fingerprint
    #: reads it (``my_day_feed.md`` §6.8 item 1).
    last_message: dict[str, str] = {}
    #: The approval mark of each thread, by row id (APR-3,
    #: ``email_app_master_plan.md`` §26.4). Only a read with the flag on
    #: gives ``approval_ask``, so with the flag off it stays empty.
    approval: dict[str, bool] = {}
    asked = failed = 0
    total = 0
    capped = False
    for row in accounts:
        if not _in_all_inboxes(row):
            continue  # D-EM-30, see the module note
        account_id = str(row["id"])
        asked += 1
        try:
            threads = await asyncio.wait_for(
                needs_reply_threads(user, account_id, per_app()), MAILBOX_TIMEOUT_S,
            )
        except Exception as exc:
            # This mailbox only. The type only, for the reason in shell_needs.
            failed += 1
            logger.warning(
                "shell.needs mailbox failed",
                extra={"provider": "email", "error": type(exc).__name__},
            )
            continue
        shown = [t for t in threads if t.get("message_id")]
        if len(threads) >= per_app():
            # The list reached the cap. The digest's own count says the real
            # number, through one indexed COUNT on this mailbox.
            try:
                total += max(len(shown), await asyncio.wait_for(
                    needs_reply_count(user, account_id), MAILBOX_TIMEOUT_S,
                ))
            except Exception as exc:
                capped = True
                total += len(shown)
                logger.warning(
                    "shell.needs mailbox count failed",
                    extra={"provider": "email", "error": type(exc).__name__},
                )
        else:
            total += len(shown)
        for thread in threads:
            if not thread.get("message_id"):
                continue  # nothing to open
            who = thread.get("who") or ""
            last_message[f"email:{account_id}:{thread['thread_id']}"] = str(
                thread["message_id"])
            if "approval_ask" in thread:
                approval[f"email:{account_id}:{thread['thread_id']}"] = (
                    thread["approval_ask"] is True)
            out.append(_item(
                id=f"email:{account_id}:{thread['thread_id']}", app="email",
                kind="needs_reply", title=thread.get("subject") or "(no subject)",
                detail=f"From {who}" if who else None,
                href=_email_href(str(thread["message_id"]), account_id),
                at=thread.get("last_message_at"),
            ))
    if asked and failed == asked:
        raise RuntimeError("every mailbox failed")
    marked = {row_id for row_id, mark in approval.items() if mark}
    if marked:
        # APR-3 (§26.4 item 2): the cut keeps a marked row first. The rows
        # it keeps then sort as before, so the needs view keeps its order.
        ranked = _sort(out)
        kept = [r for r in ranked if r["id"] in marked] + [
            r for r in ranked if r["id"] not in marked]
        rows = _sort(kept[:per_app()])
    else:
        rows = _sort(out)[:per_app()]

    def signals() -> list[Signal]:
        return [_thread_signal(row, last_message.get(row["id"]), approval.get(row["id"]))
                for row in rows]

    # A mailbox that failed costs its rows, so the total can only be a floor.
    return Found(rows, max(total, len(rows)), capped=capped or failed > 0,
                 signals=signals)


def _thread_signal(row: Item, message_id: str | None = None,
                   approval_ask: bool | None = None) -> Signal:
    """A needs-reply row as a feed signal. It keeps the row's id,
    ``email:<account id>:<thread id>``, and its link. ``message_id`` is the
    thread's last message, which the state fingerprint reads.

    ``approval_ask`` is the approval mark of the thread, read with the flag
    on (APR-3, ``email_app_master_plan.md`` §26.4 item 3). The facts then
    hold it, for the why line and the weight. None, the flag off, adds no
    fact, so the signal is the one of before."""
    _, account_id, thread_id = row["id"].split(":", 2)
    detail = row.get("detail") or ""
    who = detail[len("From "):] if detail.startswith("From ") else None
    facts: dict[str, Any] = {"who": who, "waiting_since": row.get("at"),
                             "account": account_id, "message_id": message_id}
    if approval_ask is not None:
        facts["approval_ask"] = approval_ask
    return Signal(
        signal_id=row["id"], app="email", kind="needs_reply",
        entity={"type": "thread", "id": thread_id, "label": row["title"]},
        title=row["title"],
        facts=facts,
        href=row["href"], acts=(link("open-thread", "Open thread", row["href"]),),
        at=row.get("at"),
    )


#: Where a rule row with no message opens. The email app has no link to its
#: rules history (``app/email`` reads only ``?email=`` and ``?account=``), so
#: the row opens the app.
EMAIL_HOME = "/email"


async def _email_handled(user: UserContext, since: datetime) -> list[Closed]:
    """Email's Handled read: the rules applied since ``since`` on the
    mailboxes that the needs rows read (``runner.applied_rules_since``).
    The title is the subject, or else the rule name. The link opens the
    message, or else the email app."""
    from gateway.routes.email.automation.runner import applied_rules_since
    from gateway.routes.email.transport.accounts import feed_mailboxes

    accounts = [str(r["id"]) for r in await feed_mailboxes(user) if _in_all_inboxes(r)]
    if not accounts:
        return []
    out: list[Closed] = []
    for row in await applied_rules_since(user, accounts, since, limit=per_app()):
        message = row.get("message_id")
        title = (str(row.get("subject") or "").strip()
                 or str(row.get("rule_name") or "").strip() or "(no subject)")
        out.append(Closed(
            key=f"email:{message}" if message else f"email:rule:{row['id']}",
            app="email", title=title,
            href=_email_href(str(message), str(row["account_id"])) if message else EMAIL_HOME,
            by=BY_RULES, at=_iso(row.get("created_at")),
        ))
    return out


# ── Approvals: the pending actions of the member's organization ─────────────

#: An action's plain words, by its name. The names are the ones each
#: registered handler takes (``register_action_handler``).
_ACTION_WORDS = {
    "app.publish_review": "Review an app before it publishes",
    "workflow.resume_run": "Resume a paused workflow",
    "whatsapp.broadcast": "Send a WhatsApp broadcast",
    "crm.zoho_create": "Create a record in Zoho CRM",
    "crm.zoho_update": "Change a record in Zoho CRM",
    "crm.zoho_delete": "Delete a record in Zoho CRM",
}
#: The proposers whose name says nothing to a member.
_PROPOSER_WORDS = {"crm:zoho-sync": "the Zoho CRM sync"}
#: An id, which a title never prints.
_LOOKS_LIKE_ID = re.compile(r"^[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}$",
                            re.IGNORECASE)


def _words(name: str) -> str:
    return " ".join(re.split(r"[._\-\s]+", name)).strip()


def _action_title(row: dict[str, Any]) -> str:
    """What the action does, in plain words. It prints no id."""
    action = str(row.get("action") or "").strip()
    if action == "approval.record":
        # A recorded approval names its own subject. Show the summary.
        rec = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        summary = rec.get("summary")
        if isinstance(summary, str) and summary.strip():
            summary = summary.strip()
            return summary if len(summary) <= 120 else summary[:119].rstrip() + "…"
        kind = _words(str(rec.get("kind") or "")) if isinstance(rec.get("kind"), str) else ""
        if kind:
            return kind[:1].upper() + kind[1:]
    title = _ACTION_WORDS.get(action)
    if title is None:
        if action.startswith("app.") and len(action) > len("app."):
            # An app's own tool (``routes/apps/tools.py``).
            title = f"Run {_words(action[len('app.'):])} for an app"
        else:
            words = _words(action)
            title = (words[:1].upper() + words[1:]) if words else "An action"
    if action == "whatsapp.broadcast":
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        targets = payload.get("targets")
        if isinstance(targets, list) and targets:
            title += f" to {len(targets)} chat" + ("" if len(targets) == 1 else "s")
    return title


def _proposer(actor: Any) -> str:
    """Who proposed the action, as the Approvals queue names the actor."""
    raw = str(actor or "").strip()
    if raw in _PROPOSER_WORDS:
        return _PROPOSER_WORDS[raw]
    kind, _, rest = raw.partition(":")
    name = rest.split(":")[0].strip()
    if kind == "agent" and name:
        return f"the {_words(name)} agent"
    if kind == "app" and name:
        return f"the {name} app"
    if kind == "workflow" and name:
        return "a workflow" if _LOOKS_LIKE_ID.match(name) else f"the {name} workflow"
    if kind == "user" and name:
        return _who(name)
    return _who(raw)


async def _approvals(user: UserContext) -> Found:
    import action_broker

    # The broker's bounded read of the queue, which raises on a database
    # failure (the module note). The broker binds the tenant this request
    # bound (H-201). The read is sync, so it runs in a thread, which takes
    # this context and its tenant with it.
    rows = await asyncio.to_thread(action_broker.read_pending, per_app())
    out = []
    for row in rows:
        action_id = str(row["id"])
        out.append(_item(
            id=f"approvals:{action_id}", app="approvals", kind="approval",
            title=_action_title(row), detail=f"Proposed by {_proposer(row.get('actor'))}",
            href="/approvals", at=row.get("created_at"),
        ))
    shown = _sort(out)[:per_app()]
    actions = {str(r["id"]): str(r.get("action") or "") for r in rows}

    def signals() -> list[Signal]:
        return [Signal(
            signal_id=item["id"], app="approvals", kind="approval",
            entity={"type": "action", "id": item["id"].split(":", 1)[1],
                    "label": item["title"]},
            title=item["title"],
            facts={"action": actions.get(item["id"].split(":", 1)[1], ""),
                   "proposer": (item["detail"] or "")[len("Proposed by "):]},
            # The feed's card opens the one proposal (MD-3a). The needs row
            # above keeps the queue, because nothing in the bell changes (§4.4).
            href=approval_href(item["id"].split(":", 1)[1]),
            # Class C: to approve is an outward write, so it always opens
            # the app (§11.4). The member reads the proposal there first.
            acts=(link("open-approvals", "Open Approvals",
                       approval_href(item["id"].split(":", 1)[1]), cls="C"),),
            at=item.get("at"),
        ) for item in shown]

    # The queue read stops at PER_APP and runs no count.
    return Found(shown, len(out[:per_app()]), capped=len(rows) >= per_app(),
                 signals=signals)


async def _approvals_handled(user: UserContext, since: datetime) -> list[Closed]:
    """Approvals' Handled read: the actions that a person approved or
    rejected since ``since`` (``action_broker.read_decided``). It runs in a
    thread, as ``read_pending`` does, and the thread takes the tenant."""
    import action_broker

    rows = await asyncio.to_thread(action_broker.read_decided, since, per_app())
    return [Closed(
        key=f"approvals:{row['id']}", app="approvals", title=_action_title(row),
        href="/approvals", by=closed_by(row.get("reviewed_by"), user.email or ""),
        at=_iso(row.get("reviewed_at")),
    ) for row in rows]


# ── Reminders: the member's own, once fired (WS-66 RM-2b) ───────────────────
#
# Spec: ``calendar_events_reminders.md`` §5.6 "Settled 2026-10-30 (RM-2b)".
# ONE source serves the bell and My Day (D87 to D89). It is a needs provider,
# so it has no gate. With CALENDAR_REMINDERS off it raises ``SourceAbsent``,
# and ``sources.reminders`` reads ``absent``. One card for each reminder that
# fired and is still open, computed on read from the row. The card keys on
# ``reminders:<id>``, so it changes its kind in place: ``reminder_due`` after
# the fire, ``reminder_check`` after the check-back, ``reminder_unconfirmed``
# after the loop gave up. A ``scheduled`` row has no card. The row is a link
# only (``reminder_href``). The acts in place wait for the client (D101).
# ``reminders.my_open_cards`` opens ONE tenant session, and this file opens
# none. Fence: ``tests/unit/test_reminder_loop.py``, ``test_shell_needs.py``.

#: The kinds of the source (§5.6).
REMINDER_KINDS = frozenset({"reminder_due", "reminder_check", "reminder_unconfirmed"})


def reminder_href(reminder_id: str) -> str:
    """The link of a reminder card (§5.7 item 1).

    ``do=new-chat`` is the chat's own door to a fresh chat
    (``app/chat/page.tsx`` ``ChatFullView``). Since RM-4 the page also reads
    ``reminder``: it opens a fresh chat with or without ``do``, and the
    server writes the first message (``routes/chat_reminder.py``)."""
    return f"/chat?do=new-chat&reminder={quote(reminder_id, safe='')}"


def _reminder_kind(row: dict[str, Any]) -> str:
    """The card kind of one row: its state, then its last ladder step."""
    if row.get("state") == "unconfirmed":
        return "reminder_unconfirmed"
    if row.get("step") == "check_back":
        return "reminder_check"
    return "reminder_due"


def _reminder_signal(row: dict[str, Any]) -> Signal:
    """One reminder card. The facts are times and counts only. The title is
    the member's own line of text."""
    rid = str(row["id"])
    kind = _reminder_kind(row)
    title = str(row.get("title") or "").strip() or "(untitled)"
    fire_at = _iso(row.get("fire_at"))
    href = reminder_href(rid)
    return Signal(
        signal_id=f"reminders:{rid}", app="calendar", kind=kind,
        entity={"type": "reminder", "id": rid, "label": title}, title=title,
        # `waiting_since` is the instant of the last step, so a dismissed
        # card comes back at the check-back and after a new fire (§6.8 item 1).
        facts={"fire_at": fire_at,
               "waiting_since": _iso(row.get("step_at")) or fire_at,
               "cycles": int(row.get("cycles") or 0),
               "notice": row.get("kind") == "notice",
               # RX-3: the linked object, so My Day's band can name it.
               "subject_kind": row.get("subject_kind"),
               "subject_id": row.get("subject_id")},
        href=href, acts=(link("open-reminder", "Open", href),),
        at=fire_at, urgent_at=fire_at if kind == "reminder_due" else None,
    )


async def _reminders(user: UserContext) -> Found:
    from gateway.routes.projects.reminders import my_open_cards, reminders_enabled

    if not reminders_enabled():
        raise SourceAbsent("CALENDAR_REMINDERS is off")
    rows, edge = await my_open_cards(user, now=_now(), limit=per_app() + 1)
    items = _sort([
        _item(id=f"reminders:{r['id']}", app="calendar", kind=_reminder_kind(r),
              title=r.get("title"), detail=None, href=reminder_href(str(r["id"])),
              at=r.get("fire_at"))
        for r in rows
    ])
    signals = [_reminder_signal(r) for r in rows]
    # The next fire or step of the loop is when the card set changes next,
    # so the read cache keeps the answer until then (§8.4 item 2).
    return Found(items[:per_app()], min(len(items), per_app()), capped=len(items) > per_app(),
                 signals=lambda: signals[:per_app()], next_edge=_iso(edge))


# ── AI vendor alerts (AO-2, ``customer_console.md`` §6A.17b) ────────────────
#
# One row for each AI vendor that is out of credit or low, and one "serves
# again" row for a day after it recovers. Only an admin of an org that
# PROVIDER_ALERT_ORGS lists gets a row: `admin=True` applies the admin test,
# and the flag lives inside (SourceAbsent). The rows come from the last alert
# that `gateway.provider_alerts` sent, in the tenant Redis of the org. So the
# provider writes no SQL and opens no session. Each row links to the provider
# page of the Operator Console. It has no act and no feed signal: the bell and
# the Needs you card show it, and no My Day card does.

PROVIDER_ALERT_KINDS = frozenset({"provider_alert"})


async def _provider_alerts(user: UserContext) -> Found:
    from gateway import provider_alerts

    org = str(user.organization_id or "")
    if not provider_alerts.alert_allowed(org):
        raise SourceAbsent("PROVIDER_ALERT_ORGS does not list the org")
    items: list[Item] = []
    for alert in await provider_alerts.bell_rows(org, _now()):
        title, detail = provider_alerts.words(alert.state, alert.label, alert.days_left,
                                              alert.was)
        items.append(_item(id=f"providers:{alert.provider}", app="providers",
                           kind="provider_alert", title=title, detail=detail,
                           href=provider_alerts.PROVIDER_PAGE, at=alert.at))
    shown = _sort(items)[:per_app()]
    return Found(shown, len(shown), capped=len(items) > per_app())


# ── The one registry (``my_day_feed.md`` §4.4) ─────────────────────────────


@dataclass(frozen=True)
class Provider:
    """One entry of the registry.

    ``features`` are the gates the app's routers demand: the member must
    hold each one. ``admin`` adds the admin test (``ADMIN_PERMISSION``).
    ``kinds`` are the kinds the provider may give. ``needs`` says if it
    serves the needs view of ``GET /shell/needs``, and a needs provider may
    give only the kinds of ``KIND_ORDER``.

    ``handled`` is the app's Handled read (``my_day_feed.md`` MD-2c): what
    the app closed for the member since an instant, through the app's own
    authorized read. Only the feed calls it (``handled.handled_run``), with
    the same gate as ``run``. The needs view never does.

    ``permission`` names one more grant that the member must hold, such as
    ``admin:members:read`` (MD-3b, §5.8 item 4). A member without it gets
    the source ``absent``, and the provider never runs. ``gated`` says that
    the provider runs only when ``MY_DAY_PROVIDERS`` lists its source id
    (§5.8 item 1). Only a feed-only provider may be gated.
    """

    source: str
    features: tuple[str, ...]
    run: Callable[[UserContext], Awaitable[Found]]
    kinds: frozenset[str]
    admin: bool = False
    needs: bool = True
    handled: Callable[[UserContext, datetime], Awaitable[list[Closed]]] | None = None
    permission: str | None = None
    gated: bool = False
    #: The app of the cards, when the source id is not the app id (MD-3b,
    #: §5.8 item 6). ``source_app`` reads it.
    app: str | None = None
    #: A grant that the provider reads INSIDE its run, to choose which of its
    #: cards a member gets, with no refusal of the source (KB-9b). It does not
    #: gate ``held_by``. ``cache.features_hash`` reads it with ``permission``,
    #: so a member who gains or loses it gets a new key at the next read.
    hash_permission: str | None = None
    #: EA-20b. The rows are the member's own, and the app shows them to a member
    #: with no feature. So ``held_by`` does not read ``features``.
    every_member: bool = False

    def held_by(self, user: UserContext) -> bool:
        """The gate the app's router would have applied (the module note),
        and the provider's own ``permission``."""
        if not self.every_member and not all(
                user.has_permission(f"feature:{f}") for f in self.features):
            return False
        if self.permission and not user.has_permission(self.permission):
            return False
        return not self.admin or user.has_permission(ADMIN_PERMISSION)


#: Every provider, once, by source. The order is the order they run in.
REGISTRY: dict[str, Provider] = {}


def register(provider: Provider) -> Provider:
    """Add one provider. A second entry for a source is a defect, and a
    needs provider that names a kind outside ``KIND_ORDER`` is one too."""
    if provider.source in REGISTRY:
        raise ValueError(f"the provider {provider.source!r} registers twice")
    if not provider.features or not provider.kinds:
        raise ValueError(f"the provider {provider.source!r} names no feature or no kind")
    if provider.needs and not provider.kinds <= KIND_ORDER.keys():
        raise ValueError(
            f"the needs provider {provider.source!r} gives a kind outside KIND_ORDER: "
            f"{sorted(provider.kinds - KIND_ORDER.keys())}")
    if provider.needs and any(not p.needs for p in REGISTRY.values()):
        raise ValueError("a needs provider must register before every feed-only one")
    if provider.needs and provider.gated:
        # MD-3b: the list gates the feed only. The bell never changes.
        raise ValueError(f"the needs provider {provider.source!r} is gated")
    if provider.gated and provider.handled is not None:
        # MD-3b review: `handled.handled_providers` reads the whole registry,
        # so an unlisted gated provider would still run its Handled read.
        # The slice that needs both must first filter that read by the list.
        raise ValueError(
            f"the gated provider {provider.source!r} carries a Handled read, and "
            "handled.handled_providers does not filter by MY_DAY_PROVIDERS yet")
    REGISTRY[provider.source] = provider
    return provider


# ── Decisions: one named person decides (WS-ALN ALN-2b) ─────────────────────
#
# project_alignment.md §3.2. The provider calls the decisions app's OWN list
# (`decisions.list_decisions`, the decider's open decisions), so it writes no
# SQL. It is feed-only: the bell already shows the decision as a notification
# row (verb "asked you to decide on"), so a needs row would show it twice. The
# card keys on the TASK (`tasks:<id>`), so it folds into the task's one card
# with that notification (`my_day_feed.md` §4.1). Its one act is a link: the
# task panel holds the answer, through the one answer route, until MD-8.
# The flag `DECISIONS_ORGS` gates the source: off, it reads `absent`. The source
# is gated too (`MY_DAY_PROVIDERS` must list `decisions`).
# Fence: `tests/unit/test_decisions_my_day.py`.

#: The one kind of the source.
DECISION_KINDS = frozenset({"decision"})


async def _decisions(user: UserContext) -> Found:
    from gateway.routes.projects import decisions

    if not decisions.decisions_allowed(getattr(user, "organization_id", None)):
        raise SourceAbsent("DECISIONS_ORGS does not hold the org")
    answer = await decisions.list_decisions(task_id=None, user=user)
    rows = list(answer.get("decisions") or [])
    # The decider's own list, newest first. One signal for each task: the
    # decision that closes first, with the number that wait.
    by_task: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(str(row["subject_id"]), []).append(row)

    def signals() -> list[Signal]:
        out: list[Signal] = []
        for task_id, group in by_task.items():
            first = min(group, key=lambda r: str(r.get("expires_at") or ""))
            entity = task_entity(task_id, first.get("task_title"))
            out.append(Signal(
                signal_id=f"tasks:{task_id}", app="projects", kind="decision",
                entity=entity, title=entity["label"],
                facts={"question": str(first.get("question") or ""),
                       # The directory name, as the task panel shows it.
                       "who": decision_asker(first),
                       # Not `waiting_since`: that is a state fact, and the
                       # card's fingerprint must not move for a decision.
                       "asked_at": _iso(first.get("created_at")),
                       "expires_at": _iso(first.get("expires_at")),
                       "open": len(group)},
                href=task_href(task_id),
                acts=(link("answer", "Answer", task_href(task_id)),),
                at=_iso(first.get("created_at")),
                expires_at=_iso(first.get("expires_at")),
            ))
        return out[:per_app()]

    edges = sorted(str(r["expires_at"]) for r in rows if r.get("expires_at"))
    return Found([], len(by_task), capped=len(rows) >= decisions.LIST_LIMIT,
                 signals=signals, next_edge=edges[0] if edges else None)


# ── Studio: a share that waits for the member's approval (WS-STU J2b-4a) ────
#
# ai_studio.md §14 J2b-4. ONE needs source. Its app and skill rows go to a
# holder of `studio:publish` only (the run-as rows of STU-B6c-3b do not).
# It reuses the kind `approval` with app `studio` (owner answer 29514d69,
# 2026-11-13), so KIND_ORDER and the frontend do not change. The provider
# calls the route's OWN list (`packages.list_approvals`), so it writes no SQL.
# The flags and the right are read here, because a bare 404 from the route
# would read as `failed`. The list is org-wide, so the provider drops each row
# that the store would refuse the member to approve: the owner's and the
# publisher's. The row names no manifest. It opens the approvals screen of
# J2b-4b (`STUDIO_HREF`) on its version, with `?pkg=<id>&v=<n>`. It has no feed
# signal, so My Day shows no card for it.
# Fence: `tests/unit/test_shell_needs.py`, `test_shell_needs_r8.py`.

STUDIO_HREF = "/studio/approvals"
STUDIO_APPROVAL_RIGHT = "studio:publish"

# WS-STU J2d (TOF-4b, ``ai_studio_rows/J2d.md``): the same source gives one
# row for each pending ask to share a SKILL with the org. The provider calls
# the route's own list (``skills.list_skill_shares``), so it writes no SQL. It
# drops each ask of the member, because the store refuses that approve. The
# row holds no body and no hash. A skill share needs no install (J2c), so
# ``PACKAGE_HOST_ORGS`` gates the app rows only. The row has no act: the
# holder reads the whole text on a card in the chat, and decides there. It
# opens a new chat with a drafted message (``skill_share_href``). The member
# reads the words, then sends them. The words hold ids only, no member text.


def skill_share_href(skill_id: str, version: Any) -> str:
    """The link of a skill share row: a new chat, with the ask in the box.

    ``q`` puts words in the message box with no typed mark, and nothing
    sends by itself (``app/chat/page.tsx``). The words load the pack
    ``studio-share`` by its words ("skill share"). They name the act
    (approve or reject) and the skill id and the version only, so the model
    calls ``act=approve``, which shows the card with the whole text."""
    words = (f"Review the skill share ask of skill {skill_id}, version {version}: "
             "approve or reject.")
    return f"/chat?{urlencode({'do': 'new-chat', 'q': words})}"


def _same_person(a: Any, b: Any) -> bool:
    return str(a or "").strip().lower() == str(b or "").strip().lower() != ""


async def _studio_app_rows(user: UserContext) -> tuple[list[Item], bool]:
    """The app rows of J2b-4a, and whether the route cut its list."""
    from gateway.routes.studio import packages

    answer = await packages.list_approvals(user=user, state=None)
    me = user.email
    out = []
    for row in answer.get("approvals") or []:
        if _same_person(row.get("owner_email"), me) or _same_person(row.get("published_by"), me):
            continue
        name = str(row.get("name") or "").strip() or "An app"
        version = row.get("version")
        out.append(_item(
            id=f"studio-approval:{row.get('package_id')}:{version}", app="studio",
            kind="approval", title="A share waits for your approval",
            detail=f"{name}, version {version}. Asked by {_who(row.get('requested_by'))}.",
            href=f"{STUDIO_HREF}?pkg={row.get('package_id')}&v={version}", at=row.get("requested_at"),
        ))
    out += _studio_account_rows(answer, me)
    return out, bool(answer.get("truncated") or answer.get("accounts_truncated"))


def _studio_account_rows(answer: dict[str, Any], me: str) -> list[Item]:
    """CONN-2 (task 7421). One row for each approved app whose connection waits
    for an approval: a new account, or one that was connected again. An account
    that is not connected gives no row, because an approval cannot end it."""
    out = []
    for row in answer.get("account_approvals") or []:
        if _same_person(row.get("owner_email"), me) or _same_person(row.get("published_by"), me):
            continue
        names = [str(a.get("label")) for a in row.get("accounts") or []
                 if a.get("state") in ("new", "changed")]
        if not names:
            continue
        name = str(row.get("name") or "").strip() or "An app"
        version = row.get("version")
        out.append(_item(
            id=f"studio-account:{row.get('package_id')}:{version}", app="studio",
            kind="approval", title="A connection of an app waits for your approval",
            detail=f"{name}, version {version}. Uses {', '.join(names)}.",
            href=f"{STUDIO_HREF}?pkg={row.get('package_id')}&v={version}",
            at=row.get("published_at"),
        ))
    return out


async def _studio_skill_rows(user: UserContext) -> tuple[list[Item], bool]:
    """The skill share rows of J2d, and whether the route cut its list."""
    from gateway.routes.studio import skills

    answer = await skills.list_skill_shares(user=user, state=None)
    me = user.email
    out = []
    for row in answer.get("shares") or []:
        if _same_person(row.get("owner_email"), me):
            continue
        sid = str(row.get("skill_id") or "")
        name = str(row.get("name") or "").strip() or "A skill"
        version = row.get("version")
        out.append(_item(
            id=f"studio-skill-share:{sid}:{version}", app="studio",
            kind="approval", title="A skill share waits for your approval",
            detail=f"{name}, version {version}. Asked by {_who(row.get('requested_by'))}.",
            href=skill_share_href(sid, version), at=row.get("requested_at"),
        ))
    return out, bool(answer.get("truncated"))


# STU-B6c-3b (``ai_studio_rows/B6c-3.md``, D248.3): the same source gives one
# row for each install that another person named the member to run as, while
# the member has not consented. The provider calls the route's own list
# (``packages.list_run_as_consent``), so it writes no SQL. The member is the
# session member. A member who named self, consented, withdrew or declined
# gets no row (``run_as_declined_at``, migration 614).
# ``PACKAGE_HOST_ORGS`` and ``STUDIO_RUN_AS_CONSENT_ORGS`` gate these rows, as
# they gate the route. So Reach and the feed send no row while the screen is
# dark. They need NO
# ``studio:publish``: the named member consents, and that member need not
# publish. So ``studio:publish`` is a ``hash_permission`` of the source, and
# the provider reads it inside to choose the app and skill rows. The row reuses
# the kind ``approval``, so ``KIND_ORDER`` does not change. It opens the
# package preview page, which holds the Consent and Withdraw actions.

#: The page of the consent line (``app/studio/package-preview/page.tsx``).
RUN_AS_HREF = "/studio/package-preview"
#: The id prefix of a run-as row. The client reads it (``myDay.ts``).
RUN_AS_ROW = "studio-run-as"


def run_as_href(package_id: str, scope: str) -> str:
    """The link of a run-as row: the package preview of the app, and the
    scope when it is a group."""
    query = {"pkg": package_id}
    if scope != "org":
        query["scope"] = scope
    return f"{RUN_AS_HREF}?{urlencode(query)}"


async def _studio_run_as_rows(user: UserContext) -> tuple[list[Item], bool]:
    """The run-as rows of STU-B6c-3b, and whether the route cut its list."""
    from gateway.routes.studio import packages

    # Pending rows only, so a consented install never takes a place under the cap.
    answer = await packages.read_run_as_named(user, pending_only=True)
    out = []
    for row in answer.get("items") or []:
        set_by = row.get("set_by")
        if (row.get("consented") or row.get("declined") or not set_by
                or _same_person(set_by, row.get("run_as"))):
            continue
        pid, scope = str(row.get("package_id") or ""), str(row.get("scope") or "")
        if not pid or not scope:
            continue
        out.append(_item(
            id=f"{RUN_AS_ROW}:{pid}:{scope}", app="studio", kind="approval",
            title="An app waits for your consent to run as you",
            detail=f"Named by {_who(set_by)}.",
            href=run_as_href(pid, scope), at=row.get("set_at"),
        ))
    return out, bool(answer.get("truncated"))


async def _studio_approvals(user: UserContext) -> Found:
    from gateway.package_host import flags as host_flags
    from gateway.routes.studio import flags as studio_flags

    org = getattr(user, "organization_id", None)
    if not studio_flags.studio_allowed(org):
        raise SourceAbsent("STUDIO_ORGS does not hold the org")
    host = host_flags.package_host_allowed(org)
    publisher = user.has_permission(STUDIO_APPROVAL_RIGHT)
    run_as = host and studio_flags.run_as_consent_allowed(org)
    if not publisher and not run_as:
        # No row of the source can reach this member (STU-B6c-3b).
        raise SourceAbsent("no studio:publish, and no run-as row is open for the org")
    out: list[Item] = []
    cut = skills_cut = run_as_cut = False
    if publisher:
        if host:
            rows, cut = await _studio_app_rows(user)
            out += rows
        rows, skills_cut = await _studio_skill_rows(user)
        out += rows
    if run_as:
        rows, run_as_cut = await _studio_run_as_rows(user)
        out += rows
    shown = _sort(out)[:per_app()]
    return Found(shown, len(shown),
                 capped=cut or skills_cut or run_as_cut or len(out) > per_app())


# ── Studio: a record whose timer ends soon (STU-E9c-1) ──────────────────────
#
# ai_studio_rows/E9c.md. ONE needs source, `studio_timers`, with the kind
# `timer_soon` and the app `studio`. A timer joins it when its rule names
# `warn_before` and `person`, and the row goes to the member in that person
# field while the due time is at most `warn_before` ahead, by the DB clock.
# The provider writes no SQL: `studio.timer_bell.bell_rows` opens the tenant
# session and calls `objects_store.timers_soon`, which holds every visibility
# check and fails closed. `STUDIO_TIMER_BELL_ORGS` (and `STUDIO_ORGS`) gate it
# inside, so with the flag off it reads `absent` and sends no SQL, and the
# badge counts nothing for it. The row holds no field value but the title
# that the member may read. Its `at` is the due time, for the order. It has
# no act and no feed signal. `next_edge` is the next entry or exit time.
# Fences: `TestTheTimerBell` in `tests/unit/test_shell_needs.py`, and
# `TestTheTimerBell` in `tests/unit/test_shell_needs_r8.py` (R8).

TIMER_KINDS = frozenset({"timer_soon"})
#: The Studio screen that shows one record of a package.
TIMER_HREF = "/studio/package-preview"


def timer_href(package_id: str, object_name: str, record_id: str) -> str:
    """The link of a timer row: the record, on the preview of its package."""
    return f"{TIMER_HREF}?{urlencode({'pkg': package_id, 'ro': object_name, 'rec': record_id})}"


async def _studio_timers(user: UserContext) -> Found:
    from gateway.routes.studio import flags as studio_flags
    from gateway.studio import timer_bell

    org = getattr(user, "organization_id", None)
    if not studio_flags.timer_bell_allowed(org):
        raise SourceAbsent("STUDIO_TIMER_BELL_ORGS or STUDIO_ORGS does not hold the org")
    # Never the wide cap: the read refuses more than 100 rows, and this source
    # gives no card, so the lookup of an item needs no more of it.
    found = await timer_bell.bell_rows(user, limit=PER_APP)
    items = [
        _item(id=f"studio-timer:{row.package_id}:{row.object_name}:{row.rule}:{row.record_id}",
              app="studio", kind="timer_soon", title=row.title, detail="Its timer ends soon",
              href=timer_href(row.package_id, row.object_name, row.record_id), at=row.due_at)
        for row in found.rows
    ]
    shown = _sort(items)[:per_app()]
    return Found(shown, len(items), capped=found.capped or len(items) > per_app(),
                 next_edge=found.next_edge)


# ── Integrations: a member asks an admin to connect (WS-STU I8b-1b) ────────
#
# ai_studio.md §8.2. A member who may not connect an org connection asks an
# admin (I8b-1a). This source shows the open asks to each holder of
# `integrations:manage`, the right that an org connect needs. It gives ONE row
# for each provider, with the count of the askers (dispatcher decision), so
# ten askers make one row. The row names no member: §8.2 rule 8 forbids
# member text, and the count is enough to act. It has no act. It opens the
# connect flow of the owning app (`setup_href_for`), so the admin connects
# there, and that connect clears every ask of the provider.
#
# The source writes no SQL. `attention.open_asks` is the one reader of the
# table, and it opens its own `tenant_session(org)`. The org comes from the
# session (R5). Two flags gate it inside (SourceAbsent): `STUDIO_ORGS` and
# `STUDIO_CONNECTION_GATE_ORGS`, the two flags of the ask routes. With either
# off, the source reads `absent` and sends no SQL. It gives no feed signal,
# so no My Day card holds it. Its Reach class is `none`.
# Fence: `TestTheConnectionAskSource` in `tests/unit/test_shell_needs.py`, and
# `TestTheConnectionAskSource` in `tests/unit/test_shell_needs_r8.py` (R8).

CONNECTION_ASK_KINDS = frozenset({"connection_ask"})
#: LCJ-5: the kind of a connection of the org that needs an admin.
CONNECTION_ATTENTION_KINDS = frozenset({"connection_attention"})
#: The one right that an org connect needs (``integrations_connections.may_connect``).
CONNECT_RIGHT = "integrations:manage"


def ask_label(provider: str) -> str:
    """The name of a provider in a row: the label of the connector list, or
    the name of an MCP server. Never a word that a member wrote: the names
    come from the registry, which the ask route checks (§8.2, refusal 2)."""
    from acb_common.connector_list import connector
    from gateway.connections import mcp as mcp_registry

    if provider.startswith(mcp_registry.PREFIX):
        return f"the MCP server {provider[len(mcp_registry.PREFIX):]}"
    row = connector(provider)
    return str((row or {}).get("label") or provider)


def ask_detail(askers: int) -> str:
    """The detail of a row: a count of the askers, and no name."""
    if askers == 1:
        return "1 member asked for this connection."
    return f"{askers} members asked for this connection."


async def _connection_asks(user: UserContext) -> Found:
    from acb_common import studio_flags as gate_flags
    from gateway.connections import attention
    from gateway.routes.integrations_connections import setup_href_for
    from gateway.routes.studio import flags as studio_flags

    org = str(getattr(user, "organization_id", None) or "")
    if not studio_flags.studio_allowed(org):
        raise SourceAbsent("STUDIO_ORGS does not hold the org")
    if not gate_flags.connection_gate_on(org):
        raise SourceAbsent("STUDIO_CONNECTION_GATE_ORGS does not hold the org")
    # LCJ-5: the `integrations` source keeps these rows apart from the link
    # rows, so this read keeps its own two flags and its own cap.
    asks = await attention.open_asks(org)
    askers: dict[str, set[str]] = {}
    oldest: dict[str, datetime] = {}
    for one in asks:
        askers.setdefault(one.provider, set()).add(one.member_email)
        at = _instant(one.asked_at)
        if at is not None and (one.provider not in oldest or at < oldest[one.provider]):
            oldest[one.provider] = at
    items = [
        _item(id=f"integrations:ask:{provider}", app="integrations", kind="connection_ask",
              title=f"Connect {ask_label(provider)}", detail=ask_detail(len(members)),
              href=setup_href_for(provider), at=oldest.get(provider))
        for provider, members in askers.items()
    ]
    shown = _sort(items)[:per_app()]
    # The read stops at OPEN_ASKS_LIMIT, the newest first. A full read can
    # leave out an older ask, so the counts are a floor.
    return Found(shown, len(shown),
                 capped=len(items) > per_app() or len(asks) >= attention.OPEN_ASKS_LIMIT)


# ── Integrations: a local connector that needs an admin (LCJ-5) ────────────
#
# integrations_console.md §3.11.5 and §3.8.6, task 5879. The same source as the
# asks (`integrations`), for the same holders of `integrations:manage`. It
# gives ONE row for each `link` row that needs an admin, kind
# `connection_attention`:
#   - `needs_pairing`: the program lost its credential, or no program took
#     the approval in 10 minutes. Title "Connect <source> again".
#   - `not_polling`: the row is `connected`, and its program has not polled
#     for more than 2 hours of the org's working week. Title "<source> has
#     not answered".
# The rule is `mcp.link_down_states`, and the Connections row reads the same
# rule (`Row.link_attention`), so the bell and the row never disagree.
#
# **One item until the state changes.** The id is
# `integrations:link:<name>:<state>`. A poll never changes it, and `at` is the
# last poll or the last write of the row, never the read time. So each read
# gives the same item. A new state gives a new id. A row that is well again
# gives no item, so the bell drops it.
#
# The source writes no SQL. `mcp.link_down_rows` reads the rows, the health
# keys and the working week under its own `tenant_session(org)`. The org comes
# from the session (R5). The flags: `CONNECT_GUIDE_ORGS` (this item, dark by
# default) and `LINK_CONNECTOR_ORGS` (the connector). With either off, the
# part reads nothing. The item does not ride the two Studio flags of the asks.
# The row names the server name (the name rule allows `a-z`, `0-9` and `-`
# only) and never the computer name, which the program writes.
# The deep link opens the guide dialog on the code step (`linkReconnectHref` in `lib/connectGuide.ts`).
# Fence: `tests/unit/test_link_bell.py`, and `tests/unit/test_link_bell_r8.py` (R8).

#: The words of the source of a link row, by its connector kind.
_LINK_SOURCE = {"business-central": "Business Central"}


def link_source(kind: str) -> str:
    """The product that a ``link`` row reads: Tally, unless the kind says
    Business Central (BC-OP-4a)."""
    return _LINK_SOURCE.get(kind, "Tally")


def reconnect_href(name: str) -> str:
    """The deep link of a link row that needs an admin: the Connections view,
    which opens the guide dialog on the code step (``lib/connectGuide.ts``
    ``RECONNECT_PARAM``). The name passed the name rule of the registry."""
    return f"/integrations?view=connections&reconnect={name}"


def _link_row(down: Any) -> Item:
    from gateway.connections import mcp as mcp_registry

    source = link_source(down.connector_kind)
    if down.state == mcp_registry.LINK_NEEDS_PAIRING:
        title = f"Connect {source} again"
        detail = f"The connection {down.name} needs a new code from its computer."
    else:
        title = f"{source} has not answered"
        detail = (f"The connection {down.name} has not called for more than "
                  "2 working hours.")
    return _item(id=f"integrations:link:{down.name}:{down.state}", app="integrations",
                 kind="connection_attention", title=title, detail=detail,
                 href=reconnect_href(down.name), at=down.at)


async def _link_attention(user: UserContext) -> list[Item] | None:
    """The link rows of the bell, or ``None`` when the part is dark for the
    org: ``CONNECT_GUIDE_ORGS`` or ``LINK_CONNECTOR_ORGS`` does not hold it."""
    from acb_auth import connector_pairing
    from gateway.connections import mcp as mcp_registry
    from gateway.routes.integrations_connections import connect_guide_allowed

    org = str(getattr(user, "organization_id", None) or "")
    if not (connect_guide_allowed(org) and connector_pairing.link_connector_allowed(org)):
        return None
    return [_link_row(d) for d in await mcp_registry.link_down_rows(org)]


# ── Integrations: an API connection that needs an admin (FLOW-6) ───────────
#
# integrations_console.md §3.11.5, task 5245. The same source and the same
# holders of `integrations:manage`. ONE row for each API connection that reads
# `reconnect` or `more_access`, kind `connection_attention`. The rule is
# `connect.attention`, which the console reads too.
#
# **One item until the state changes.** The id is
# `integrations:api:<name>:<state>`. A row that is well again, or that an
# admin disconnected, gives no item. ⚠️ `at` is None on purpose: a token
# refresh writes `updated_at` each hour, so a date would move while the state
# stays, and the row stores no time of the change.
#
# The source writes no SQL (`api_connections.attention_rows`, one
# `tenant_session(org)`). The org comes from the session (R5). The flags:
# `API_CONNECTIONS_ORGS` and `API_RECONNECT_ORGS` (dark by default). With
# either off, the part reads nothing. It does not ride the Studio flags.
# Fence: `TestTheApiConnectionBell` in `tests/unit/test_shell_needs.py`, and
# `test_flow6_*` in `tests/unit/test_api_connect_r8.py` (R8).

#: What each reason code needs, in words. The reasons come in the order of the
#: states, so the first one belongs to the state of the title.
_API_NEED = {
    "token_refused": "It needs a new sign-in.",
    "operations_changed": "Its actions changed, so an admin must approve them again.",
    "missing_scope": "Some of its actions need more access.",
    "new_operations": "Some of its actions need more access.",
}
_API_NEED_ELSE = "It does not work now."
#: Where an API with no deep link opens: its row in the list.
CONNECTIONS_HREF = "/integrations?view=connections"


def _api_row(found: Any) -> Item:
    from gateway.connections.api import connect

    more = found.state == connect.ATTENTION_MORE_ACCESS
    return _item(id=f"integrations:api:{found.name}:{found.state}", app="integrations",
                 kind="connection_attention",
                 title=(f"Give {found.label} more access" if more
                        else f"Connect {found.label} again"),
                 detail=_API_NEED.get(next(iter(found.reasons), ""), _API_NEED_ELSE),
                 href=connect.connect_href(found.name) or CONNECTIONS_HREF, at=None)


async def _api_attention(user: UserContext) -> list[Item] | None:
    """The API connections of the bell, or ``None`` when the part is dark for
    the org."""
    from acb_common.api_connections_flag import api_connections_allowed, api_reconnect_allowed

    org = str(getattr(user, "organization_id", None) or "")
    if not (api_connections_allowed(org) and api_reconnect_allowed(org)):
        return None
    from gateway.routes import api_connections

    return [_api_row(r) for r in await api_connections.attention_rows(org)]


async def _integrations(user: UserContext) -> Found:
    """The `integrations` source: the asks (WS-STU I8b-1b), the link rows
    (LCJ-5) and the API connections (FLOW-6). Each part keeps its own flags.
    The source reads ``absent`` only when every part is dark, so a holder on
    no flag sees no change.

    FLOW-6b (task 7255): a part that raises leaves the rows of the others. The
    count is then a floor (``capped``). With no row left, the error goes on and
    the source reads ``failed``, because an empty ``ok`` says "nothing waits"."""
    parts: list[Found] = []
    broke: Exception | None = None
    for name, read in (("asks", _connection_asks), ("links", _link_attention),
                       ("apis", _api_attention)):
        try:
            got = await read(user)
        except SourceAbsent:
            continue
        except Exception as exc:
            # The TYPE only, as in `_attempt`: the text can hold the parameters.
            logger.warning("shell.needs integrations part failed part=%s error=%s",
                           name, type(exc).__name__)
            broke = broke or exc
            continue
        if got is not None:
            parts.append(got if isinstance(got, Found) else Found(got, len(got), capped=False))
    items = [row for part in parts for row in part.rows]
    if broke is not None and not items:
        raise broke
    if not parts:
        raise SourceAbsent("no part of the integrations source is on for the org")
    return Found(_sort(items)[:per_app()], sum(part.total for part in parts),
                 capped=broke is not None or len(items) > per_app()
                 or any(part.capped for part in parts))


# ── Studio: an org connection that an app needs broke (WS-STU I10a-2b) ─────
#
# ai_studio_rows/I10a.md, "The decisions of I10a-2b". An open `broken` row of
# `integration_attention` (I10a-1) names a provider. This source gives ONE row
# for each such provider, kind `connection_broken`, app `integrations`, to:
#   - the `connected_by` of an org row of the provider that is not
#     `connected` (`store.broken_by`). A member row never counts.
#   - the owner of a Studio app that a live org install names
#     (`resolve.owners_naming`, the rule of `NAMED_IN_ORG_SQL`).
# Any other member gets no row. The row names the provider only: no member and
# no app of another owner. It opens the connect flow of the owning app
# (`setup_href_for`), and a reconnect clears the `broken` row.
#
# The source writes no SQL and opens no session. `attention.open_breaks` reads
# the rows under its own `tenant_session(org)`. When it finds none, the source
# stops. Else `attention.break_audience` opens ONE `tenant_session(org)` for
# the two reads. The org comes from the session (R5). Two flags gate it inside
# (SourceAbsent): `STUDIO_ORGS` and `STUDIO_CONNECTION_GATE_ORGS`. With either
# off, the source reads `absent` and sends no SQL. It gives no feed signal.
# Its Reach class is `none`. The client `NEEDS_SOURCE_APP` does not map it, so
# it never overwrites the count of the `integrations` asks (`countsByApp`).
# Fence: `TestTheConnectionBrokenSource` in `tests/unit/test_shell_needs.py`,
# and `TestTheConnectionBrokenSource` in `tests/unit/test_shell_needs_r8.py` (R8).

CONNECTION_BROKEN_KINDS = frozenset({"connection_broken"})
#: The detail of a broken row. It names no member and no app.
BROKEN_DETAIL = "An app needs this connection, and it stopped working."


async def _connection_breaks(user: UserContext) -> Found:
    from acb_common import studio_flags as gate_flags
    from gateway.connections import attention
    from gateway.routes.integrations_connections import setup_href_for
    from gateway.routes.studio import flags as studio_flags

    org = str(getattr(user, "organization_id", None) or "")
    if not studio_flags.studio_allowed(org):
        raise SourceAbsent("STUDIO_ORGS does not hold the org")
    if not gate_flags.connection_gate_on(org):
        raise SourceAbsent("STUDIO_CONNECTION_GATE_ORGS does not hold the org")
    me = str(getattr(user, "email", None) or "").strip().lower()
    if "@" not in me:
        return Found([], 0, capped=False)
    breaks = await attention.open_breaks(org)
    if not breaks:
        return Found([], 0, capped=False)
    audience = await attention.break_audience(org, {b.provider for b in breaks})
    mine = {provider for provider, member in audience if member == me}
    items = [
        _item(id=f"studio_connections:broken:{b.provider}", app="integrations",
              kind="connection_broken", title=f"Reconnect {ask_label(b.provider)}",
              detail=BROKEN_DETAIL, href=setup_href_for(b.provider), at=b.asked_at)
        for b in breaks if b.provider in mine
    ]
    shown = _sort(items)[:per_app()]
    return Found(shown, len(items),
                 capped=len(items) > per_app() or len(breaks) >= attention.OPEN_BREAKS_LIMIT)


# ── CSY-12: an MCP server that stopped answering the chat ──────────────────
#
# chat_connected_systems.md §3.6 and §3.7. After 3 failed turns in a row, the
# chat writes ONE note for the server in the tenant Redis of the org
# (`acb_common.mcp_health`, the claim is atomic in all processes). This source
# gives one row for each open note, kind `server_down`, app `integrations`, to
# the admin in the `connected_by` of the registry row. A row that names no
# member (empty, or the move of an old row) goes to each member who holds
# `integrations:manage`, the gate of the source. So does a row whose admin left
# the org or lost the right: `resolve_access_in_org`, the one access read, says
# so (no header). Any other member gets no row.
# The row opens the server's panel, where the Test button is. A good turn, a
# good call or a Test that passes deletes the note, so the row goes, and the
# next outage writes a new one. Each open note also starts one background
# probe (`mcp_health_probe.schedule`, §3.6 rule 5). The read does not wait on it.
#
# The source reads the notes first, and opens no session of its own. Only when
# one is open does `mcp.enabled_meta` read the rows, under its own
# `tenant_session(org)`, with no header. That read can move an old row first
# (`migrate_legacy`), as every registry read does. A server that left the
# registry, or is off, gets no row. The org comes from the session (R5). `MCP_SERVER_HEALTH_ORGS`
# gates it inside (SourceAbsent). It gives no feed signal. Its Reach class is
# `none`: no mail and no push. The client `NEEDS_SOURCE_APP` does not map it,
# so it never overwrites the count of the `integrations` asks.
# Fence: `TestTheServerDownSource` in `tests/unit/test_mcp_server_health.py`.

SERVER_DOWN_KINDS = frozenset({"server_down"})
#: The words of each reason code of ``mcp_health.REASONS``.
SERVER_DOWN_REASON = {
    "timeout": "it timed out",
    "connect_failed": "the connection failed",
    "server_error": "the server gave an error",
    "no_answer": "it did not answer",
}


def server_href(name: str) -> str:
    """The panel of one MCP server in the console, where the Test button is."""
    return "/integrations?" + urlencode({"view": "connections", "server": name})


async def _holds_connect_right(email: str, org: str) -> bool:
    """True when *email* is an active member of *org* who holds
    ``integrations:manage``. The one access read, by the org of the session.
    A fault reads as no: a read error (the read fails closed) and a pool
    timeout (``IdentityUnavailable``) alike. Then the row goes to each holder
    of the right, so a fault never hides an outage. It never raises but a
    cancel."""
    from acb_auth.access import resolve_access_in_org

    try:
        access = await resolve_access_in_org(email, org)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the class only
        logger.warning("shell.needs mcp_health owner unread",
                       extra={"provider": "mcp_health", "error": type(exc).__name__})
        return False
    return bool(access.is_active and access.has(CONNECT_RIGHT))


async def _servers_down(user: UserContext) -> Found:
    from acb_common import mcp_health
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_health_probe

    org = str(getattr(user, "organization_id", None) or "")
    if not mcp_health.health_org_allowed(org):
        raise SourceAbsent("MCP_SERVER_HEALTH_ORGS does not hold the org")
    me = str(getattr(user, "email", None) or "").strip().lower()
    if "@" not in me:
        return Found([], 0, capped=False)
    notes = await mcp_health.open_notes(org)
    if not notes:
        return Found([], 0, capped=False)
    rows = {srv.name: srv for srv in await mcp_registry.enabled_meta(org)}
    # `enabled_meta` gives only connected rows. `live` checks it again, so a
    # disabled server never gets a probe.
    mcp_health_probe.schedule(org, [n.server for n in notes
                                    if n.server in rows and mcp_health_probe.live(rows[n.server])])
    items: list[Item] = []
    holds: dict[str, bool] = {}
    for note in notes:
        srv = rows.get(note.server)
        if srv is None:
            continue
        owner = str(srv.connected_by or "").strip().lower()
        if "@" in owner and owner != me:
            if owner not in holds:
                holds[owner] = await _holds_connect_right(owner, org)
            if holds[owner]:
                continue
        label = str(srv.label or srv.name)
        why = SERVER_DOWN_REASON.get(note.reason, SERVER_DOWN_REASON["no_answer"])
        items.append(_item(
            id=f"mcp_health:{note.server}", app="integrations", kind="server_down",
            title=f"{label} is not answering the chat",
            detail=f"The chat skips it for now, because {why} in 3 turns in a row. "
                   "Open it and run Test.",
            href=server_href(note.server),
            at=datetime.fromtimestamp(note.at, UTC)))
    shown = _sort(items)[:per_app()]
    return Found(shown, len(items), capped=len(items) > per_app())


# ── WhatsApp: a number whose token Meta refused (WS-20 WA-C4b) ─────────────
#
# whatsapp_message_manager.md §12.4.2, task 6693. WA-C4a marks the number. This
# source gives ONE row for each marked number, kind `connection_attention`, app
# `integrations`:
#   - a number of a member: to its owner only. An admin never sees it.
#   - a company number: to each holder of `integrations:manage`.
# The gate is `feature:whatsapp`, the gate of each route that connects a number
# again. So a person without the app gets no row. The reconnect of a company
# number also needs `WHATSAPP_BOTS_ORGS`. This source does not read that flag.
#
# The id is `whatsapp:reauth:<account id>`, and `at` is the time of the mark. So
# each read gives the same row. A new token clears the mark, and the row goes.
# The source writes no SQL: `reauth.marked_numbers` reads under its own
# `tenant_session(org)`. The org comes from the session (R5).
# `WHATSAPP_REAUTH_ORGS` gates it inside (SourceAbsent), before any SQL. It
# gives no feed signal. Its Reach class is `none`: no mail and no push. The
# client `NEEDS_SOURCE_APP` does not map it, and `countsByApp` leaves its rows
# out, so it never changes the count of the `integrations` source.
# Fence: `tests/unit/test_wa_reauth_bell.py`, and the bell part of
# `tests/unit/test_wa_reauth_r8.py` (R8).

WHATSAPP_REAUTH_TITLE = {
    "member": "Reconnect your WhatsApp number",
    "org": "Reconnect the company WhatsApp number",
}
WHATSAPP_REAUTH_HREF = {
    "member": "/whatsapp/numbers",
    "org": "/integrations?view=connections",
}


async def _whatsapp_numbers(user: UserContext) -> Found:
    from gateway.routes.whatsapp import reauth

    org = str(getattr(user, "organization_id", None) or "")
    if not reauth.reauth_enabled(org):
        raise SourceAbsent("WHATSAPP_REAUTH_ORGS does not hold the org")
    me = str(getattr(user, "email", None) or "").strip()
    if "@" not in me:
        return Found([], 0, capped=False)
    rows = await reauth.marked_numbers(
        org, email=me, company=user.has_permission(CONNECT_RIGHT), limit=per_app() + 1)
    items = [
        _item(id=f"whatsapp:reauth:{r.id}", app="integrations", kind="connection_attention",
              title=WHATSAPP_REAUTH_TITLE[r.owner_kind],
              # The name comes first, because the bell cuts a long line.
              detail=f"{r.display_name or r.phone_number}: "
                     "WhatsApp no longer accepts the sign-in.",
              href=WHATSAPP_REAUTH_HREF[r.owner_kind], at=r.updated_at)
        for r in rows
    ]
    shown = _sort(items)[:per_app()]
    return Found(shown, len(shown), capped=len(items) > per_app())


# ── An invite to link WhatsApp (WN-6) ──────────────────────────────────────
#
# proactive_reach.md §20.7, task 7157. An admin invited the member. ONE row, to that
# member only, for 7 days, and it goes when the member links a phone. The row IS the
# invite: no mail, no push and no WhatsApp message goes out (Reach class `none`). It
# names no number and it is no yes. The member links and chooses on the page.
#
# `WHATSAPP_TEAM_INVITE_ORGS` gates it inside (SourceAbsent), before any SQL. So does
# `team.link_open`, because a row must not open a page that cannot link. This file
# writes no SQL, and the org comes from the session (R5). The client
# `NEEDS_SOURCE_APP` does not map the source, so it adds to no count of an app.
# My Day shows a card for it with one act, "Link". A link bumps no version of the
# feed, so `next_edge` ends a cached answer after 60 seconds, as for a Reconnect card.
# Fence: `tests/unit/test_whatsapp_team_r8.py`.

WHATSAPP_INVITE_KINDS = frozenset({"whatsapp_invite"})
WHATSAPP_INVITE_WHY = "An admin invited you. Link your phone, then say yes or no to messages."


async def _whatsapp_invite(user: UserContext) -> Found:
    from gateway.routes.whatsapp_channel import flags as wa_flags
    from gateway.routes.whatsapp_channel import team

    org = str(getattr(user, "organization_id", None) or "")
    if not wa_flags.team_invite_on(org) or not await team.link_open(org):
        raise SourceAbsent("WHATSAPP_TEAM_INVITE_ORGS does not hold the org, "
                           "or a member cannot link yet")
    me = str(getattr(user, "email", None) or "").strip()
    at = await team.open_invite(org, me) if "@" in me else None
    if at is None:
        return Found([], 0, capped=False)
    title, href, when = "Link your WhatsApp", "/settings/notifications", _iso(at)
    card = Signal(
        signal_id="whatsapp:invite", app="integrations", kind="whatsapp_invite",
        entity={"type": "connection", "id": "whatsapp", "label": title}, title=title,
        # A new invite has a new time, so a card that the member hid comes back once.
        facts={"waiting_since": when}, href=href,
        acts=(link("link", "Link", href),), at=when)
    return Found([_item(
        id=card.signal_id, app=card.app, kind=card.kind, title=title,
        detail=WHATSAPP_INVITE_WHY, href=href, at=when)], 1, capped=False,
        signals=lambda: [card],
        next_edge=_iso(_now() + timedelta(seconds=OWN_RECONNECT_EDGE_S)))


# ── The member's own mail and calendar that need a new sign-in (OB-16a) ─────
#
# onboarding.md §12.5, task 1357. Two sources behind one flag, one for each app,
# so a member with one app gets the rows of that app, and a failed read of one
# app keeps the rows of the other. The kind is `connection_attention`.
#   - `own_mailboxes`, gate `feature:email`: the member's private mailboxes. A
#     shared mailbox is never here, because a reader cannot sign in for it.
#   - `own_calendars`, gate `feature:tasks`, the gate of the calendar routes. It
#     also needs `CALENDAR_SYNC_READ`, as the Reconnect button does.
#
# The link opens the screen that holds the one-click Reconnect, never the page of
# the provider. `at` is the last good sync, so a retry of the loop does not move
# the row. This file writes no SQL. `OWN_RECONNECT_ORGS` gates both inside
# (SourceAbsent), before any SQL.
#
# Each row is also a feed signal, so My Day has a card for it. The card has one
# act, "Reconnect", which opens the same screen. Both use the id prefix
# `own_account`, because an id `email:<account>:...` is a mail thread. The row goes
# on the next read of the bell. The feed keeps an answer in its cache, and a sign-in
# bumps no version. So `next_edge` ends that answer after 60 seconds while a card is
# open. `waiting_since` is a state fact, so a dismissed card comes back when the
# sign-in ends again after a good sync. The client `NEEDS_SOURCE_APP` does not map
# the sources, so they change no count of an app. The rows never yield (`_fit`).
# Fences: `test_own_reconnect.py` and `test_own_reconnect_r8.py` (R8).

#: Seconds that the feed may keep an answer that holds a Reconnect card.
OWN_RECONNECT_EDGE_S = 60
OWN_RECONNECT_TITLE = {"email": "Reconnect your mailbox", "calendar": "Reconnect your calendar"}
OWN_RECONNECT_WHY = {
    "email": "The sign-in ended, so new mail does not arrive.",
    "calendar": "The sign-in ended, so new events do not arrive.",
}


def _own_reconnect_found(app: str, rows: list[dict[str, Any]]) -> Found:
    """The rows and the cards of one app. The address comes first in a row,
    because the bell cuts a long line."""
    items: list[Item] = []
    signals: dict[str, Signal] = {}
    title, why = OWN_RECONNECT_TITLE[app], OWN_RECONNECT_WHY[app]
    for row in rows:
        account, at = str(row["id"]).lower(), _iso(row.get("at"))
        address = str(row.get("address") or "").strip()
        href = ("/email?" + urlencode({"account": account}) if app == "email"
                else "/calendar?settings=1")
        signal = Signal(
            signal_id=f"own_account:{app}:{account}", app=app, kind="connection_attention",
            entity={"type": "connection", "id": account, "label": address or title},
            title=f"{title}: {address}" if address else title,
            facts={"own": app, "waiting_since": at}, href=href,
            acts=(link("reconnect", "Reconnect", href),), at=at,
        )
        signals[signal.signal_id] = signal
        items.append(_item(
            id=signal.signal_id, app=app, kind=signal.kind, title=title,
            detail=f"{address}: {why}" if address else why, href=href, at=at))
    shown = _sort(items)[:per_app()]
    return Found(shown, len(items), capped=len(items) > per_app(),
                 signals=lambda: [signals[i["id"]] for i in shown],
                 next_edge=_iso(_now() + timedelta(seconds=OWN_RECONNECT_EDGE_S))
                 if items else None)


def _own_reconnect_org(user: UserContext) -> str:
    from gateway.own_reconnect import own_reconnect_on

    org = str(getattr(user, "organization_id", None) or "")
    if not own_reconnect_on(org):
        raise SourceAbsent("OWN_RECONNECT_ORGS does not hold the org")
    return org


async def _own_mailboxes(user: UserContext) -> Found:
    from gateway.routes.email.transport.accounts import dead_mailboxes

    _own_reconnect_org(user)
    return _own_reconnect_found("email", await dead_mailboxes(user))


async def _own_calendars(user: UserContext) -> Found:
    from gateway.calendar_sync.flags import read_allowed
    from gateway.own_reconnect import dead_calendars

    org = _own_reconnect_org(user)
    me = str(getattr(user, "email", None) or "").strip().lower()
    if not me or not read_allowed(org, me):
        raise SourceAbsent("the calendar sync is off for the member")
    return _own_reconnect_found("calendar", await dead_calendars(org, me))


# ── The member's own agent sign-ins that end soon (EA-20b) ──────────────────
#
# external_agent_access.md §10.10, task 7332. ONE row for all of them, so a member
# with many old sign-ins gets one line. It shows while a notice counts. A use
# removes it, and so does the end. Two cases have two texts. A tool that can still
# renew keeps its sign-in when the member opens it. An old one cannot sign in any
# more, and the tool makes a NEW sign-in, so that text asks for nothing. Each
# sign-in with a notice is in the row, so none of them ends with no word.
# `waiting_since` is the newest notice, so a card that the member hid comes back
# when the set of sign-ins gets a new newest one. This file writes no SQL.
# `AGENT_UNUSED_SIGNIN_ORGS` gates it inside (SourceAbsent), before any SQL. The
# verified host comes first, as in the list (§10.5). The name is a claim of the
# program, so it stands only in `detail`, never in the title or in a card.
# Fence: `test_agent_signin_sweep_r8.py` (R8).

OWN_AGENTS_HREF = "/integrations?view=agents"
OWN_AGENTS_WHY = {
    "agents": "Nobody used it lately, so it ends soon. To keep one that still works, open the tool now.",
    "agents_old": "It can no longer sign in, so it leaves your list soon. You need to do nothing.",
}


def _agent_program(row: Any) -> str:
    """The verified host of a sign-in, and then the name that it gives itself."""
    host = re.sub(r"^[a-z][a-z0-9+.-]*://", "", (row.client_origin or "").strip(),
                  flags=re.I).rstrip("/")[:60] or "Unknown agent"
    name = (row.client_name or "").strip()[:60]
    return f"{host} ({name})" if name and name not in (host, row.client_origin) else host


def _agent_programs(rows: list[Any]) -> str:
    """Up to three programs of *rows*, and the number of the others."""
    names = list(dict.fromkeys(_agent_program(r) for r in rows))
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


async def _own_agents(user: UserContext) -> Found:
    from acb_auth import agent_oauth, agent_tokens
    from gateway.routes.projects.filters import live_run_sql

    org = str(getattr(user, "organization_id", None) or "")
    if not agent_oauth.unused_signins_allowed(org):
        raise SourceAbsent("AGENT_UNUSED_SIGNIN_ORGS does not hold the org")
    rows = await agent_tokens.unused_notices(
        org, str(getattr(user, "email", None) or ""), live_run_sql("r"))
    if not rows:
        return Found([], 0, capped=False)
    # Each sign-in is told. One that still works comes first: only there can the
    # member act.
    works, old = [r for r in rows if r.works], [r for r in rows if not r.works]
    n = len(rows)
    left = max(1, math.ceil((rows[0].ends_at - _now()).total_seconds() / 86400))
    when = "in 1 day" if left == 1 else f"in {left} days"
    parts = []
    if works:
        title = "1 agent sign-in ends soon" if n == 1 else f"{n} agent sign-ins end soon"
        parts.append(f"{_agent_programs(works)}: no use lately. To keep"
                     f" {'it' if len(works) == 1 else 'them'}, open the tool.")
    else:
        title = ("1 old agent sign-in leaves your list" if n == 1
                 else f"{n} old agent sign-ins leave your list")
    if old:
        parts.append(f"{_agent_programs(old)}: {'it' if len(old) == 1 else 'they'} can no"
                     " longer sign in, so you need to do nothing.")
    parts.append(f"{'It' if n == 1 else 'The first one'} ends {when}.")
    detail, own = " ".join(parts), "agents" if works else "agents_old"
    at = _iso(max(r.noticed_at for r in rows))
    signal = Signal(
        signal_id="own_account:integrations:agent_signins", app="integrations",
        kind="connection_attention",
        entity={"type": "connection", "id": "agent_signins", "label": title}, title=title,
        facts={"own": own, "waiting_since": at}, href=OWN_AGENTS_HREF,
        acts=(link("open", "Open", OWN_AGENTS_HREF),), at=at,
    )
    return Found([_item(
        id=signal.signal_id, app=signal.app, kind=signal.kind, title=title,
        detail=detail, href=OWN_AGENTS_HREF, at=at)], 1, capped=False, signals=lambda: [signal],
        next_edge=_iso(_now() + timedelta(seconds=OWN_RECONNECT_EDGE_S)))


# ── CRM: a new record from a web form (CRM-FORMS S8) ────────────────────────
#
# crm_conversational.md "S8 build notes", navigation_shell.md §7.2 amendment.
# One row for each lead, contact or deal that holds an open form task of the
# member. The CRM app's own read (`activities.my_form_records`) opens the one
# tenant session, so this file writes no SQL (§5.2 rules 6 and 7). The row
# clears when the member completes or deletes the task, so it has no read
# state and no act. It gives no feed signal, so no My Day card holds it.
#
# The gate, in the order of the CRM router: `feature:crm` (the Provider), then
# the forms flag (`CRM_FORMS_ORGS` with the CRM switch), then the access rule.
# A closed flag and a 403 of the access rule each raise `SourceAbsent` BEFORE
# any read, so the source reads `absent`, never `failed`, and sends no SQL.
#
# ⚠️ The title (the task subject) and the detail (the record name) hold
# visitor text. The bell draws them as plain text, and the assistant's
# `home_read` gives them to the model in one untrusted frame (FX-62).
# Fences: `TestTheFormBell` in `tests/unit/test_shell_needs.py`, and
# `TestTheFormBell` in `tests/unit/test_shell_needs_r8.py` (R8).

# UX-1c (task 5558): the same source gives a CRM admin one row for each form
# with a failed submission (`forms.my_form_notices`), and one row for each
# form that is full today. The rows keep the kind `form_record`, so the client
# draws them with no change. Each holds the form name, never a visitor value.
# They are derived on each read, so the public door does nothing for them.

# UX-8 (task 5018, FX-47): the same source gives the member who owns a
# private mailbox one row for each mailbox with thank-you mails that wait for
# a reconnect (`form_mail.my_waiting_mails`). No admin right is needed, since
# only the owner can reconnect. `CRM_FORMS_MAIL_ORGS` and `feature:email` gate
# the read, and a row shows only while the mailbox needs a reconnect by the
# rule of the Email page (`auth_failure.needs_reconnect`). The row
# holds the count and the mailbox address, never a visitor value. These rows
# come first among the notices, inside the same cap of 5.

FORM_KINDS = frozenset({"form_record"})
#: The most notice rows, so they never push each record row out of the source.
FORM_NOTICE_MAX = 5
#: Seconds the notice read may take inside the provider.
FORM_NOTICE_TIMEOUT_S = 1.0


def _mail_wait_items(rows: list[dict[str, Any]]) -> list[Item]:
    """The rows of the mails that wait for a reconnect (UX-8), one for each
    mailbox. The link opens the Email page on that mailbox, which shows its
    reconnect banner."""
    out: list[Item] = []
    for row in rows:
        n, mailbox = int(row["waiting"]), str(row["mailbox_id"]).lower()
        out.append(_item(
            id=f"crm_forms:mail_wait:{mailbox}", app="crm", kind="form_record",
            title=("Reconnect your mailbox. 1 thank-you mail waits." if n == 1
                   else f"Reconnect your mailbox. {n} thank-you mails wait."),
            detail=row.get("address"), href="/email?" + urlencode({"account": mailbox}),
            at=row.get("last_at")))
    return out


#: The group of each form row that is no new record, by the start of its id
#: (task 5567). The client gives each group its own words
#: (``FORM_GROUP_LABELS`` in ``lib/shell/myDay.ts``).
_FORM_GROUPS = (("crm_forms:failed:", "form_failed"), ("crm_forms:full:", "form_full"),
                ("crm_forms:mail_wait:", "form_mail_wait"), ("crm_forms:taken:", "form_taken"))


def _form_groups(items: list[Item], org: Any) -> list[Item]:
    """Each form row with its ``group``, for an org on ``CRM_FORM_RETRY_ORGS``.
    For each other org the rows keep their keys, so the bell draws as before."""
    from gateway.routes.crm import flags

    if flags.form_retry_allowed(org):
        for item in items:
            group = next((g for start, g in _FORM_GROUPS if item["id"].startswith(start)), None)
            if group is not None:
                item["group"] = group
    return items


def _form_notice_items(notices: list[dict[str, Any]], *, at_failed: bool = False) -> list[Item]:
    """The rows of the form notices. The id of a full row holds the UTC day, so
    a form gives at most one such row for each day. With *at_failed*, the row of
    the failed answers opens them in the Results tab (task 5567)."""
    from gateway.retrieval.sources import crm_form_href

    out: list[Item] = []
    for row in notices:
        form_id, name = row["form_id"], row.get("name")
        href = crm_form_href(form_id)
        if row["failed"]:
            many = row["failed"] > 1
            out.append(_item(
                id=f"crm_forms:failed:{form_id}", app="crm", kind="form_record",
                title=(f"{row['failed']} form answers did not reach the CRM" if many
                       else "A form answer did not reach the CRM"),
                detail=name, href=crm_form_href(form_id, failed=True) if at_failed else href,
                at=row.get("failed_at")))
        if row["full_today"]:
            out.append(_item(
                id=f"crm_forms:full:{form_id}:{row['day']}", app="crm", kind="form_record",
                title="A form is full for today", detail=name, href=href,
                at=row.get("last_at")))
    return out


async def _taken_down(user: UserContext) -> list[Item]:
    """The web forms that our own staff closed (task 5900), for a CRM admin. A
    fault costs only these rows, and the log holds the error type only."""
    from gateway.retrieval.sources import crm_form_href
    from gateway.routes.crm import access, forms

    if not user.has_permission(access.ADMIN_PERMISSION):
        return []
    try:
        rows = await asyncio.wait_for(
            forms.my_taken_down(user, limit=per_app()), FORM_NOTICE_TIMEOUT_S)
    except Exception as exc:
        logger.warning("shell.needs form takedowns failed",
                       extra={"provider": "crm_forms", "error": type(exc).__name__})
        return []
    return [_item(
        id=f"crm_forms:taken:{row['form_id']}", app="crm", kind="form_record",
        title=branded("Metorite closed a web form"),
        detail=f"{row.get('name') or 'A form that is gone'}: {row['reason']}",
        href=crm_form_href(row["form_id"]), at=row.get("at")) for row in rows]


async def _crm_forms(user: UserContext) -> Found:
    # The two reads run at once: a form that our staff closed shows in each
    # state of the company, and it must not make the other rows wait. The first
    # read never raises. The fault of the second is raised here, after both end.
    taken, rows = await asyncio.gather(
        _taken_down(user), _crm_form_rows(user), return_exceptions=True)
    if isinstance(taken, BaseException):
        raise taken
    if isinstance(rows, SourceAbsent) and taken:
        return Found(_sort(taken), len(taken), capped=False)
    if isinstance(rows, BaseException):
        raise rows
    records, others = rows
    # A form that our staff closed comes first, then the waiting mails, then the
    # admin notices. They come before the records, so new records never push
    # them out.
    notices = taken + others
    items = notices[:FORM_NOTICE_MAX] + _sort(records)
    shown = _form_groups(_sort(items[:per_app()]), getattr(user, "organization_id", None))
    # Each read asks for one row more than the cap, so more rows than the cap
    # make the count a floor.
    return Found(shown, len(shown),
                 capped=len(items) > per_app() or len(notices) > FORM_NOTICE_MAX)


async def _crm_form_rows(user: UserContext) -> tuple[list[Item], list[Item]]:
    """The record rows, then the notices: the waiting mails and the admin
    notices. It raises ``SourceAbsent`` when the member has no web forms."""
    from gateway.retrieval.sources import crm_href
    from gateway.routes.crm import access, activities, flags, form_mail, forms

    org = getattr(user, "organization_id", None)
    if not flags.forms_allowed(org):
        raise SourceAbsent("CRM_FORMS_ORGS or the CRM switch does not hold the org")
    try:
        await access.require_crm_access(user)
    except HTTPException as exc:
        if exc.status_code == 403:
            raise SourceAbsent("the CRM access rule refuses the member") from None
        raise
    found = await activities.my_form_records(user, limit=per_app() + 1)
    records = [
        _item(id=f"crm_forms:{row['record_kind']}:{row['record_id']}", app="crm",
              kind="form_record", title=row.get("subject"), detail=row.get("label"),
              href=crm_href(row["record_kind"], row["record_id"]), at=row.get("created_at"))
        for row in found
    ]

    # Each notice read has its own session and its own time limit, and the two
    # run at once: a fault costs only its own rows, never the record rows or
    # the other notices. The log holds the error type only.
    async def admin_notices() -> list[Item]:
        if not user.has_permission(access.ADMIN_PERMISSION):
            return []
        try:
            return _sort(_form_notice_items(await asyncio.wait_for(
                forms.my_form_notices(user, limit=per_app() + 1), FORM_NOTICE_TIMEOUT_S),
                at_failed=flags.form_retry_allowed(org)))
        except Exception as exc:
            logger.warning("shell.needs form notices failed",
                           extra={"provider": "crm_forms", "error": type(exc).__name__})
            return []

    async def mail_waits() -> list[Item]:
        # The row opens the Email page, so a member without it gets none.
        if not flags.forms_mail_allowed(org) or not user.has_permission("feature:email"):
            return []
        try:
            return _sort(_mail_wait_items(await asyncio.wait_for(
                form_mail.my_waiting_mails(user, limit=per_app() + 1), FORM_NOTICE_TIMEOUT_S)))
        except Exception as exc:
            logger.warning("shell.needs form mail waits failed",
                           extra={"provider": "crm_forms", "error": type(exc).__name__})
            return []

    waits, admin = await asyncio.gather(mail_waits(), admin_notices())
    return records, waits + admin


# Approvals runs LAST of the needs providers (the module note). Three of them
# also carry a Handled read (MD-2c). Projects has none: a closed task is
# My Tasks' row, and a read notification closed nothing.
register(Provider("tasks", ("projects",), _tasks, frozenset({"overdue", "due_today"}),
                  handled=_tasks_handled))
register(Provider("projects", ("projects",), _projects, frozenset({"notification"})))
register(Provider("email", ("email",), _email, frozenset({"needs_reply"}),
                  handled=_email_handled))
# WS-STU I8b-1b: the connection asks register right after email, before
# studio, so approvals stays last. The gate is `feature:integrations` and the
# right `integrations:manage` (`permission`). The two flags live inside.
# LCJ-5: the same source gives the link rows that need an admin
# (`_integrations`), under the same gate and right, with their own two flags.
# FLOW-6: so do the API connections that need an admin.
register(Provider("integrations", ("integrations",), _integrations,
                  CONNECTION_ASK_KINDS | CONNECTION_ATTENTION_KINDS,
                  permission=CONNECT_RIGHT))
# WS-STU I10a-2b: the broken org connections register right after
# `integrations`. The gate is `feature:studio`, with no permission: an app
# owner builds in Studio, and an owner of an org connection holds `feature:*`.
# The two flags live inside (SourceAbsent).
register(Provider("studio_connections", ("studio",), _connection_breaks,
                  CONNECTION_BROKEN_KINDS, app="integrations"))
# CSY-12: the MCP servers that stopped answering register right after the
# broken connections. The gate is `feature:integrations` and the right
# `integrations:manage` (`permission`), the right of the Test. The flag lives
# inside (SourceAbsent).
register(Provider("mcp_health", ("integrations",), _servers_down, SERVER_DOWN_KINDS,
                  permission=CONNECT_RIGHT, app="integrations"))
# WS-20 WA-C4b: the WhatsApp numbers that need a new sign-in register right
# after the MCP servers. The gate is `feature:whatsapp`, with no permission,
# because the owner of a number holds no admin right. `integrations:manage`
# chooses the company rows inside the run, so it joins the cache key
# (`hash_permission`). The flag lives inside (SourceAbsent).
register(Provider("whatsapp_numbers", ("whatsapp",), _whatsapp_numbers,
                  CONNECTION_ATTENTION_KINDS, hash_permission=CONNECT_RIGHT,
                  app="integrations"))
# WN-6: the invite to link WhatsApp registers right after the WhatsApp numbers. The
# gate is `feature:chat`, the gate of the link routes. The flag lives inside
# (SourceAbsent).
register(Provider("whatsapp_invite", ("chat",), _whatsapp_invite,
                  WHATSAPP_INVITE_KINDS, app="integrations"))
# OB-16a: the member's own mailboxes and calendars that need a new sign-in register
# right after the WhatsApp numbers. No permission: each row is the member's own.
# The flag lives inside (SourceAbsent).
register(Provider("own_mailboxes", ("email",), _own_mailboxes,
                  CONNECTION_ATTENTION_KINDS, app="email"))
register(Provider("own_calendars", ("tasks",), _own_calendars,
                  CONNECTION_ATTENTION_KINDS, app="calendar"))
# EA-20b: the member's own agent sign-ins that end soon. Each member has
# that list in Integrations, with no feature (`GET /agent-access/connections`), so
# each member gets the notice. The flag lives inside (SourceAbsent).
register(Provider("own_agents", ("integrations",), _own_agents,
                  CONNECTION_ATTENTION_KINDS, app="integrations", every_member=True))
# WS-STU J2b-4a: Studio registers before the reminders, so approvals stays last and the reminders stay beside it. The
# flags live inside. STU-B6c-3b: the right `studio:publish` chooses the app and
# skill rows inside the run (`hash_permission`), so a member with no right
# still gets the run-as rows.
register(Provider("studio", ("studio",), _studio_approvals, frozenset({"approval"}),
                  hash_permission=STUDIO_APPROVAL_RIGHT, app="studio"))
# STU-E9c-1: the timers that end soon register right after `studio` and before
# `providers`. The gate is `feature:studio`, and the flags live inside
# (SourceAbsent). It has no permission, because the person field names the member.
register(Provider("studio_timers", ("studio",), _studio_timers, TIMER_KINDS, app="studio"))
# CRM-FORMS S8: a new record from a web form registers right after
# `studio_timers` and before `providers`, so approvals stays last. The gate is
# `feature:crm`, and the forms flag and the access rule live inside (SourceAbsent).
# UX-1c: `admin:access:manage` chooses the form notices inside the run, so it
# joins the cache key (`hash_permission`).
register(Provider("crm_forms", ("crm",), _crm_forms, FORM_KINDS, app="crm",
                  hash_permission="admin:access:manage"))
# AO-2: the AI vendor alerts of the operator org, for its admins only. It
# registers before the reminders, so approvals stays last and the reminders
# stay beside it. The gate is `feature:chat`: the alert says the chat fell
# over. PROVIDER_ALERT_ORGS gates it inside (SourceAbsent).
register(Provider("providers", ("chat",), _provider_alerts, PROVIDER_ALERT_KINDS,
                  admin=True))
# WS-66 RM-2b: the reminders register before approvals, which stays last. The
# gate is `feature:projects`, the gate of the reminder routes. It has no
# Handled read, and the flag lives inside the provider (SourceAbsent).
register(Provider("reminders", ("projects",), _reminders, REMINDER_KINDS, app="calendar"))
register(Provider("approvals", ("approvals",), _approvals, frozenset({"approval"}),
                  admin=True, handled=_approvals_handled))
# WS-ALN ALN-2b: feed-only, so it registers after every needs provider. The
# gate is `feature:projects`, the gate of the decisions routes. It is gated
# like the other feed-only sources (MD-3b): it runs only while MY_DAY_PROVIDERS
# lists `decisions`, so an org with no decision costs no read on a poll. The
# flag DECISIONS_ORGS still gates it inside (SourceAbsent), and gates every
# route. Turn on both to show the card.
register(Provider("decisions", ("projects",), _decisions, DECISION_KINDS,
                  needs=False, gated=True, app="projects"))


def needs_providers() -> list[Provider]:
    """The needs subset, in the order it runs."""
    return [p for p in REGISTRY.values() if p.needs]


def listed_sources() -> frozenset[str]:
    """The ONE reader of ``MY_DAY_PROVIDERS`` (``my_day_feed.md`` §5.8 item
    1): the source ids of the gated providers that may run. Ids are trimmed
    and in lower case, with a comma between them. Empty by default. It is
    read on each call, but ``get_settings`` caches the Settings for the life
    of the process. So a change of the list takes effect only when the
    gateway restarts, and the restart is the act of the flip. The read
    cache's ``features_hash`` covers the list through this function, so no
    stored answer from before the restart is served after it."""
    from acb_common.settings import get_settings

    raw = str(get_settings().my_day_providers or "")
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def source_app(source: str) -> str:
    """The app id of a source, for the ``source_apps`` map of the feed answer
    (MD-3b, §14.1a). A source with no ``app`` is its own app."""
    provider = REGISTRY.get(source)
    if provider is None:
        return source
    return provider.app or provider.source


def feed_only_providers() -> list[Provider]:
    """The providers that serve the feed only. They run after the needs ones.

    A gated provider is here only when ``MY_DAY_PROVIDERS`` lists its source
    (MD-3b). Each kind stays in ``REGISTRY``, so the prefs and the state POST
    accept it while the provider is dark."""
    listed = listed_sources()
    return [p for p in REGISTRY.values()
            if not p.needs and (not p.gated or p.source in listed)]


#: source → (the feature its app's router demands, the provider), for the
#: needs view. A view of ``REGISTRY``, kept by name for its readers. The
#: order here is the order the providers run in, not the order of the feed.
PROVIDERS: dict[str, tuple[str, Callable[[UserContext], Awaitable[Found]]]] = {
    p.source: (p.features[0], p.run) for p in needs_providers()
}
#: The sources that also demand the admin test (owner decision, 2026-10-10).
ADMIN_SOURCES = frozenset(p.source for p in REGISTRY.values() if p.admin)


def _sort(items: list[Item]) -> list[Item]:
    """The feed's order: by kind, then by time in the kind's direction.

    A row with no time goes last in its kind.
    """
    def key(item: Item) -> tuple[int, int, float]:
        at = _instant(item.get("at"))
        if at is None:
            return (KIND_ORDER[item["kind"]], 1, 0.0)
        stamp = at.timestamp()
        return (KIND_ORDER[item["kind"]], 0,
                -stamp if NEWEST_FIRST[item["kind"]] else stamp)

    return sorted(items, key=key)


@router.get("/needs")
async def shell_needs(
    limit: int = DEFAULT_LIMIT,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """What needs this member now, from the apps the member holds."""
    if not user.email:
        raise HTTPException(status_code=401, detail="Authentication required")
    size = max(1, min(int(limit), MAX_LIMIT))
    return needs_answer(await needs_run(user), size)


@dataclass
class Run:
    """One run of some providers: the needs rows and what each source did."""

    items: list[Item] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)
    totals: dict[str, int] = field(default_factory=dict)
    capped: list[str] = field(default_factory=list)
    #: What each source that read ``ok`` found, by source.
    found: dict[str, Found] = field(default_factory=dict)


async def needs_run(user: UserContext) -> Run:
    """The needs providers, in today's order, on today's budget. The needs
    route and the feed both call this, so they make one run of each."""
    return await run_providers(user, needs_providers(), budget_s=TOTAL_BUDGET_S,
                               timeout_s=PROVIDER_TIMEOUT_S, event="shell.needs")


async def _attempt(provider: Provider, user: UserContext, timeout: float,
                   event: str) -> Found | str:
    """One provider's run: what it found, or ``absent`` or ``failed``. It
    never raises, except a cancel of the whole read.

    Each run writes one log line with ``elapsed_ms``, the time from the start
    of the run to its end (MD-3c, ``my_day_feed.md`` §5.9 item 7). The rule
    for a flip of ``MY_DAY_PROVIDERS`` takes the p95 of each provider from
    these lines. A run that ends well writes ``provider answered``. A run
    that the ceiling cancels writes ``provider passed the ceiling``
    (:func:`_run_bounded`). Each field is in the TEXT of the line
    (:func:`_log_run`)."""
    key = provider.source
    began = time.monotonic()

    def _ms() -> int:
        return int((time.monotonic() - began) * 1000)

    try:
        found = await asyncio.wait_for(provider.run(user), timeout)
    except SourceAbsent:
        # A refusal, not a failure (MD-3b, §5.8 item 4).
        _log_run(_answer_level(event), event, "answered", key, _ms(), outcome="absent")
        return "absent"
    except TimeoutError:
        _log_run(logging.INFO, event, "timed out", key, _ms())
        return "failed"
    except Exception as exc:
        # The error's TYPE only. A database error's text can carry the
        # query's parameters, which hold the member's address. An app's
        # own refusal (HTTPException) lands here too.
        _log_run(logging.WARNING, event, "failed", key, _ms(), error=type(exc).__name__)
        return "failed"
    _log_run(_answer_level(event), event, "answered", key, _ms(), outcome="ok")
    return found


#: The event of the feed-only providers (``feed.feed_cards``). Their run
#: logs each answer at INFO, for the measure of §5.9 item 7.
FEED_EVENT = "shell.feed"


def _answer_level(event: str) -> int:
    """INFO for a feed-only provider, DEBUG for a needs provider. The needs
    providers run on each poll of the bell, and the measure needs only the
    feed-only ones (MD-3c fix round 1)."""
    return logging.INFO if event == FEED_EVENT else logging.DEBUG


def _log_run(level: int, event: str, what: str, key: str, ms: int, **fields: str) -> None:
    """One line of a provider run, with every field in its TEXT.

    ⚠️ The stdlib handler of the gateway prints ``%(message)s`` alone
    (``acb_common._log.configure_logging``), so a field in ``extra`` never
    reaches the journal. The p95 of §5.9 item 7 comes from these lines, so
    ``provider=``, ``elapsed_ms=`` and the other fields go in the text."""
    tail = "".join(f" {name}={value}" for name, value in fields.items())
    logger.log(level, "%s provider %s provider=%s%s elapsed_ms=%d",
               event, what, key, tail, ms)


def _record(run: Run, key: str, outcome: Found | str) -> None:
    """Put one provider's outcome in ``run``."""
    if isinstance(outcome, str):
        run.sources[key] = outcome
        return
    found = outcome
    run.sources[key] = "ok"
    run.found[key] = found
    run.items.extend(found.rows[:per_app()])
    run.totals[key] = max(found.total, len(found.rows[:per_app()]))
    if found.capped:
        run.capped.append(key)


#: Seconds that a cancelled run waits for its cancelled providers, so each
#: one closes its session before the read unwinds. It is short, so a stuck
#: release cannot hang the cancel. It also runs when the ceiling fires, so
#: it counts in the feed's worst case (``feed.FEED_TOTAL_S``).
CANCEL_WAIT_S = 0.1


async def _run_bounded(user: UserContext, providers: list[Provider], *, limit: float,
                       slots: int, ceiling_s: float | None, event: str) -> Run:
    """The feed-only providers (MD-3b, §5.8 item 3): ``slots`` run at once at
    most, so a feed read holds ``slots`` pool connections at most for them.
    Each provider's ``limit`` starts when it takes a slot, not when the run
    starts. At ``ceiling_s`` from the start, a provider that still waits for
    a slot or still runs is cancelled, and reads ``failed``."""
    run = Run()
    held = [p for p in providers if p.held_by(user)]
    gate = asyncio.Semaphore(max(1, slots))

    #: When each provider took its slot, for the line of a cancelled run.
    started: dict[str, float] = {}
    cut: float | None = None

    async def _slot(provider: Provider) -> Found | str:
        async with gate:
            # The limit starts here, when the provider holds its slot.
            started[provider.source] = time.monotonic()
            return await _attempt(provider, user, limit, event)

    tasks = {p.source: asyncio.ensure_future(_slot(p)) for p in held}
    if tasks:
        try:
            await asyncio.wait(tasks.values(), timeout=ceiling_s)
        finally:
            # Past the ceiling, or a cancel of the whole read: stop the rest,
            # and wait briefly so each one closes its session first.
            cut = time.monotonic()
            late = [t for t in tasks.values() if not t.done()]
            for task in late:
                task.cancel()
            if late:
                await asyncio.wait(late, timeout=CANCEL_WAIT_S)
    for provider in providers:
        task = tasks.get(provider.source)
        outcome: Found | str
        if task is None:
            outcome = "absent"
        elif not task.done() or task.cancelled() or task.exception() is not None:
            # A cancel skips the handlers of `_attempt`, so the measure of a
            # run cut at the ceiling is here: its time from its slot to the
            # cut. Without it the p95 would drop the slowest runs. A provider
            # that never got a slot ran for 0 ms.
            began = started.get(provider.source)
            ms = 0 if began is None or cut is None else int((cut - began) * 1000)
            _log_run(logging.INFO, event, "passed the ceiling", provider.source, ms,
                     started="yes" if began is not None else "no")
            outcome = "failed"
        else:
            outcome = task.result()
        _record(run, provider.source, outcome)
    return run


async def run_providers(user: UserContext, providers: list[Provider], *,
                        budget_s: float, timeout_s: float, event: str,
                        slots: int | None = None, ceiling_s: float | None = None) -> Run:
    """Run ``providers`` one after another, each inside what is left of
    ``budget_s``. A provider the member does not hold reads ``absent``, and
    so does one that raises :class:`SourceAbsent`. One that fails, refuses
    or runs out of time reads ``failed``, and never fails the run.

    With ``slots`` set (the feed-only providers, MD-3b, §5.8 item 3), up to
    ``slots`` providers run at the same time. Each gets its own limit,
    ``min(timeout_s, budget_s)``, from the moment it starts, so a slow one
    fails alone. ``ceiling_s`` bounds the whole run (:func:`_run_bounded`).
    The outcomes go into ``run`` in the order of ``providers``, as before."""
    if slots is not None:
        return await _run_bounded(user, providers, limit=min(timeout_s, budget_s),
                                  slots=slots, ceiling_s=ceiling_s, event=event)
    run = Run()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + budget_s
    for provider in providers:
        key = provider.source
        if not provider.held_by(user):
            run.sources[key] = "absent"
            continue
        left = deadline - loop.time()
        if left <= 0.05:
            run.sources[key] = "failed"
            continue
        _record(run, key, await _attempt(provider, user, min(timeout_s, left), event))
    return run


def needs_answer(run: Run, size: int) -> dict[str, Any]:
    """The answer of ``GET /shell/needs`` for one run (§7.2 contract).

    ``totals`` is how many need the member in each source that answered:
    the true count where the app's read knows it, else the rows found.
    ``capped`` names the sources whose total is a floor (the read stopped
    at PER_APP). The sidebar reads both, because the cut to ``size`` can
    drop one app's rows from ``items`` entirely (the replies sort last).
    A source that failed or is absent has no entry in either.
    """
    return {**_fit(run.items, size), "totals": run.totals, "capped": run.capped,
            "sources": run.sources}


def _fit(items: list[Item], size: int) -> dict[str, Any]:
    """The first ``size`` rows. A yielding kind takes only the room left.

    ``count`` is the rows sent, as before. ``total`` is every row the
    sources gave before the cut to ``size``, so the shell's bell can say 45
    when it shows 30 (NS-6). Each source gives ``PER_APP`` at most, so
    ``total`` is a floor, not a full count of what waits.
    """
    def yields(item: Item) -> bool:
        return item["kind"] in YIELDING_KINDS and not item["id"].startswith(OWN_ACCOUNT)

    own = _sort([i for i in items if not yields(i)])[:size]
    rest = _sort([i for i in items if yields(i)])[:size - len(own)]
    feed = _sort(own + rest)
    return {"count": len(feed), "total": len(items), "items": feed}
