"""Projects · the personal lens — one task store, seen as my own work.

Spec: ``project-docs/specs/project_management_app.md`` §3.11-§3.12, §6.1 ·
**D-PM-6 (revised 2026-08-06)** · ticket WS-27e.

    GET   /projects/my/inbox                     → my work, with my overlay
    GET   /projects/my/inbox?untriaged=true      → …the rows I have not looked at (S6e)
    GET   /projects/my/led                       → the projects I lead (S6e)
    GET   /projects/my/tasks/{task_id}/lanes     → the lanes one of mine can be in (S6e)
    GET   /projects/my/tasks/{task_id}           → one of them, same shape
    GET   /projects/my/project                   → my personal project
    POST  /projects/my/project                   → …creating it if absent
    POST  /projects/my/tasks                     → quick capture into it
    POST  /projects/my/tasks/batch               → many captures, one transaction
    POST  /projects/my/tasks/{task_id}/organize  → one clarify decision, atomically
    PATCH /projects/tasks/{task_id}/personal     → set MY overlay on a task
    GET   /projects/my/contexts                  → the contexts I actually use
    GET   /projects/my/today                     → my date and my zone (WS-46 P7)
    GET   /projects/my/today?with_tasks=true     → …and my Today set (WS-MDC CC-2)

**There is no sync here, and that is the whole point.** A task assigned to a
member is not copied into their inbox — it *is* the row in their inbox. So
completing it in the personal view completes it for the project, because there
is one row and one status; and a project manager watching the board sees the
same fact at the same instant.

What is per-member is the **overlay**: disposition, context, energy, defer.
Two people assigned the same task legitimately hold different ones — the person
doing it says NEXT, the person who delegated it says WAITING — which a single
column on ``pm_tasks`` could not express. That is not an edge case; it is what
delegation looks like.

**Identity comes from the session, never from a parameter.** Every route here
resolves the caller and scopes to them; there is deliberately no `?member=`,
so no request can be made to read or write somebody else's practice.
"""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.db import current_tenant
from fastapi import BackgroundTasks, Depends, HTTPException
from gateway.calendar_sync.flags import invites_allowed, mail_rsvp_allowed, rsvp_allowed
from gateway.routes.projects import today_rule
from gateway.routes.projects.cascade import complete_subtree, emit_all
from gateway.routes.projects.core import (
    _FINISHED_SQL,
    ACTOR_VIA,
    CLOSING_CATEGORIES,
    SESSION_ORG,
    ListResponse,
    Page,
    TaskModel,
    Visibility,
    _bindable,
    _placeholder,
    _tenant_session,
    acting_task_source,
    actor,
    assert_project_open_for_writes,
    assert_task_project_open,
    clean_payload,
    coerce_write_values,
    diff_changes,
    drop_task_roots,
    emit,
    finished_home,
    from_jsonb,
    grant_personal_owner,
    insert_row,
    load_default_status,
    load_visible_task,
    mask_task_roots,
    mine_binds,
    mine_clause,
    next_task_number,
    now,
    on_lists_clause,
    parent_lane_status,
    record_activity,
    record_field_change,
    require_organization_of,
    resolve_organization_id,
    resolve_visibility,
    router,
    row_to_dict,
    run_reach,
    run_visibility,
    seed_order_board,
    status_order_sql,
    status_owner_id,
    task_row,
    task_visibility_clause,
    touch_task,
    transient_as_409,
    update_row,
    vis_reach,
)
from gateway.routes.projects.due_day import (
    date_only,
    day_start,
    local_date,
    noon_of,
    zone_name,
)
from gateway.routes.projects.filters import (
    attach_agent_state,
    attach_assignees,
    attach_parent_context,
)

# `notifications` imports only `core` and `watchers`, so this direction adds no
# cycle — the same note `notifications` itself carries about `watchers`, and the
# same import `tasks`, `bulk` and `activities` already take.
from gateway.routes.projects.mine import READY_AGENT_SQL
from gateway.routes.projects.notifications import EXCERPT_CHARS, notify
from gateway.routes.projects.tasks import (
    _TRACKED_TASK_FIELDS,
    DeleteResponse,
    MoveTask,
    delete_task_in,
    move_task_in,
)
from gateway.routes.projects.text_links import Saved, link_from_text
from gateway.routes.tasks.email_origin import public_origin, reveal_owned_origins
from gateway.routes.tasks.entries import events_enabled, read_my_entries
from gateway.routes.tasks.priority import important_from_importance
from pydantic import BaseModel
from sqlalchemy import text

if TYPE_CHECKING:
    from gateway.routes.tasks.email_link import ThreadMarkedDone

_log = get_logger("gateway.projects.personal")

#: Migration 48's vocabulary, unchanged — WS-27h had to move every old task row
#: onto these and a renamed disposition would make that a translation.
DISPOSITIONS: tuple[str, ...] = (
    "INBOX", "NEXT", "WAITING", "SOMEDAY", "PROJECT", "REFERENCE", "DONE", "TRASH",
)

ENERGIES: tuple[str, ...] = ("low", "medium", "high")

#: The name a member's personal project is created with. Not shown as a project
#: in team lists — it carries `personal_owner`, which every team read excludes.
PERSONAL_PROJECT_NAME = "My tasks"


class PersonalIn(BaseModel):
    """The overlay a member may set on a task. All optional; `null` clears.

    The second group is the **scheduled block** (migration 187, WS-39 S3a). It
    is on the overlay for the same reason ``disposition`` is: two people
    assigned one task each block their own time for it, and a column on
    ``pm_tasks`` would let one silently overwrite the other. The task's
    ``due_at`` is the opposite case — one deadline, shared by everyone — and
    stays on the task, reachable only through the ordinary task routes.
    """

    disposition: str | None = None
    next_action: str | None = None
    context: str | None = None
    energy: str | None = None
    #: ⚠️ RETIRED by D77 (2026-09-23). Kept on the model only so a stale
    #: client that sends it is REFUSED by name (`RETIRED_OVERLAY_KEYS`)
    #: instead of being dropped with a 200. The estimate is
    #: `pm_tasks.estimate_mins`, written through `PATCH /projects/tasks/{id}`.
    time_estimate_mins: int | None = None
    is_two_minute: bool | None = None
    defer_until: str | None = None

    # ── the block ───────────────────────────────────────────────────────────
    scheduled_start: str | None = None
    scheduled_end: str | None = None
    #: NULL means "never stated", which the reader resolves as flexible. It is
    #: deliberately not the same as an explicit ``false`` — see migration 187.
    flexible: bool | None = None
    is_hard_date: bool | None = None
    actual_start: str | None = None
    actual_end: str | None = None

    # ── the prioritisation matrix (migration 188) ───────────────────────────
    #: ⚠️ RETIRED by D78 (2026-09-24). Important and Leveraged are ONE shared
    #: answer on the task: `pm_tasks.importance >= 2` and `pm_tasks.leveraged`.
    #: The model keeps both fields only so a stale client that sends one is
    #: REFUSED by name (`RETIRED_OVERLAY_KEYS`). Nothing writes them here.
    #: `urgent` is absent on purpose: it is DERIVED from `due_at`.
    important: bool | None = None
    leveraged: bool | None = None
    deep_work: bool | None = None
    kept_mine: bool | None = None

    #: Manual drag rank in this member's own list. Float so a drop between two
    #: neighbours takes the midpoint instead of renumbering everything after it.
    sort_key: float | None = None

    # ── Waiting-For (migration 188) ─────────────────────────────────────────
    #: {name, email} of whoever the work is with, or null to clear.
    #: ⚠️ 188 CHECKs that `waiting_on IS NULL OR delegated_at IS NOT NULL` — a
    #: chase with no since-when renders with no age — so `set_personal`
    #: validates the MERGED pair before writing, exactly as the block does.
    waiting_on: dict | None = None
    delegated_at: str | None = None
    expected_by: str | None = None
    #: When I last chased the person I am waiting on.
    #: ⚠️ This said "set by the nudge SENDER, which is owner-gated and unbuilt",
    #: which conflated two acts. `POST /tasks/{id}/nudge` writes it now — one
    #: in-app notification, AGENT-SAFE (§9.12.9). An OUTWARD message (mail,
    #: WhatsApp) is the owner-gated one, and is still unbuilt. Accepted on a
    #: PATCH as well, so a client can clear it.
    last_nudged_at: str | None = None

    # ── Today's focus (migration 507, WS-MDC CC-2) ──────────────────────────
    #: My mark "today's focus": my today as ``YYYY-MM-DD``, or null to clear.
    #: Any other date is a 422. A mark past my cap is a 409
    #: ``focus_cap_reached`` (:func:`mark_focus`, ``today_rule``). Only the
    #: single PATCH takes a mark. The bulk route refuses one.
    focus_on: str | None = None


#: PF-3 (`one_projects_app.md` §9f.5 item 7). What the member did with the guess
#: of a capture line: kept it, changed it, or had no strong guess. It is a count
#: for the flip of `PLAIN_FLOW_ORGS`. It goes to the log and to no table.
Filed = Literal["kept", "changed", "none"]


def _log_filing(filed: str | None) -> None:
    """One line for each task that a capture line made. It holds no text."""
    if filed:
        _log.info("projects.filing", guess=filed)


class CaptureIn(BaseModel):
    title: str
    next_action: str | None = None
    context: str | None = None
    due_at: str | None = None
    #: The body of the thought, not just its headline. `pm_tasks.description`
    #: is where it lands — a fact about the WORK, shared by everyone assigned,
    #: which is why it is here and not on the overlay. Added for the Tasks
    #: lens (WS-39 S3a-client): the app has captured notes since it shipped,
    #: and a capture route that silently dropped them would have lost the
    #: contents of every emailed-in task on the first page load after cutover.
    notes: str | None = None
    #: A block on MY calendar, written into my overlay in the same
    #: transaction (WS-47 WAC-4b). The Calendar is the scheduled time of a
    #: task (D52-D54), so "block 8:30 to 10:30" is a capture with a block.
    scheduled_start: str | None = None
    scheduled_end: str | None = None
    #: The list that the add row of My tasks files into: one of
    #: :data:`ADD_DISPOSITIONS` (WS-64 MW-2, `one_projects_app.md` §9d.3 item
    #: 2). Such a task is planned, so it is never in To sort. None is a capture.
    disposition: str | None = None
    #: The shared start date, ``YYYY-MM-DD``. An add under Today starts today.
    start_date: str | None = None
    #: PF-3 — see :data:`Filed`. A capture that stays in To sort sends it.
    filed: Filed | None = None


#: The lists that an add may state (WS-64 MW-2). DONE goes through the done
#: lane, and TRASH and REFERENCE are no place for new work.
ADD_DISPOSITIONS = ("NEXT", "WAITING", "SOMEDAY")

#: How many captures one batch request may carry. The Tasks app's multi-line
#: capture pastes a list, and a list is tens of lines, not thousands. Bounded
#: for the reason `bulk.MAX_BULK` is: one request that can fill the table is a
#: denial-of-service surface, not a feature.
MAX_BATCH = 100


class BatchCaptureIn(BaseModel):
    """Many thoughts, one transaction. Each item is an ordinary :class:`CaptureIn`."""

    items: list[CaptureIn]


class OrganizeAssignee(BaseModel):
    """Who a decision hands the work to. `email` is the identity when present;
    `name` alone is accepted because the picker may hold a person with no
    address yet (the same rule ``lens.ts::lensDelegateItem`` applies)."""

    name: str
    email: str | None = None
    provider_user_id: str | None = None


class OrganizeIn(BaseModel):
    """One clarify decision — the personal-lens twin of
    ``routes/tasks/items.py::OrganizeRequest`` (WS-39 S6a).

    Two of that model's fields are deliberately absent. ``account_id`` named a
    connected workspace, and there are none (D52). ``status`` was a provider
    stage; under one store the lane is the project's own status, and the
    client resolves a stage NAME to a ``status_id`` through
    ``PATCH /projects/tasks/{id}`` (my_tasks_cutover.md §4.6), not here.
    """

    kind: str
    next_action: str | None = None
    outcome: str | None = None
    context: str | None = None
    energy: str | None = None
    time_estimate_mins: int | None = None
    due_at: str | None = None
    project_id: str | None = None
    assignee: OrganizeAssignee | None = None
    subtasks: list[str] | None = None
    #: S6g — the promote answers Clarify collects when a PERSONAL task is
    #: filed into a company project: the destination's required custom fields
    #: (migration 192), passed to the ONE move seam the way `MoveTask` takes
    #: them. Without them a promote from Clarify was refused after the card
    #: had already moved the row.
    custom_fields: dict | None = None
    #: D-PM-38 decision 4 (S5). A promote from Clarify takes the task's
    #: subtasks along, as the Move dialog's ticked box does. Passed to the ONE
    #: move seam (`MoveTask.include_subtasks`). FALSE by default, so the chat
    #: tool's organize and every old caller move one task.
    include_subtasks: bool = False
    #: PF-3 — see :data:`Filed`. Only the capture line sends it.
    filed: Filed | None = None


#: A clarify `kind` → the overlay disposition it states. The vocabulary
#: `routes/tasks/items.py::_KIND_TO_DISPOSITION` carried, moved here because
#: that module retired with the old task store and this one does not. One change from
#: it, and it is the point: ``do-now`` is DONE there and is NOT a disposition
#: here — under one store a task is completed through the project's done
#: lane (`_complete`), never by writing DONE onto my view of it
#: (task_manager_app.md §13.5a decision 1).
ORGANIZE_KINDS: dict[str, str] = {
    "next": "NEXT", "calendar": "NEXT", "delegate": "WAITING",
    "someday": "SOMEDAY", "do-now": "DONE", "reference": "REFERENCE",
    "trash": "TRASH", "project": "NEXT",
}

#: The kinds that carry an ACTION, so a next action is required.
_ACTIONABLE_KINDS = ("next", "calendar", "delegate", "project")


# ── The derived disposition ─────────────────────────────────────────────────

def derive_disposition(
    *, status_category: str, is_mine: bool, has_assignee: bool,
) -> str:
    """The disposition a member has NOT stated, read off the task itself.

    The same lens the ClickUp pull has always applied (``routes/tasks/sync.py``),
    lifted here so both halves of the app agree about what an untriaged task
    means:

        closed in the tool          → DONE
        backlog-ish                 → SOMEDAY
        assigned to me              → NEXT
        assigned to somebody else   → WAITING
        unassigned                  → INBOX

    Derived, never written. Storing it on first read would turn "never triaged"
    into "triaged to NEXT" and quietly empty the Weekly Review — the one
    question that review exists to ask is which tasks the member has not looked
    at, and that is exactly the rows with no stated disposition.
    """
    if status_category in CLOSING_CATEGORIES:
        return "DONE"
    if status_category == "backlog":
        return "SOMEDAY"
    if is_mine:
        return "NEXT"
    if has_assignee:
        return "WAITING"
    return "INBOX"


def effective_disposition(
    stated: str | None, *, status_category: str | None, is_mine: bool,
    has_assignee: bool,
) -> str:
    """The disposition a member SEES: stated where triaged, derived otherwise,
    and never in contradiction with the task's shared status (D77).

    Completion is a fact about the WORK — it is the task's lane — so it wins
    over anything the member stated:

        stated TRASH                      → TRASH (my removal, not a completion)
        the lane closes (done/cancelled)  → DONE, whatever I stated
        stated DONE, the lane is open     → NEXT (a teammate reopened it)
        stated anything else              → as stated
        nothing stated                    → :func:`derive_disposition`

    ⚠️ **Read-side only. Nothing is written.** A stated DONE on a reopened
    task stays stored, so ``is_triaged`` stays true: the member triaged it
    once, and the Weekly Review must not ask again. Measured before D77: a
    teammate reopened a task in Projects and it stayed DONE in My Tasks, and
    a task Projects moved to Done kept my stated NEXT.

    One function, called by every reader — the inbox (`_project_task`), the
    planner (`planning._pm_row`) and the AI seam (`item_lens._pm_item`). A
    second copy of the rule in any of them is the mirror D77 removes.
    """
    category = str(status_category or "")
    if stated == "TRASH":
        return "TRASH"
    if category in CLOSING_CATEGORIES:
        return "DONE"
    if stated == "DONE":
        return "NEXT"
    if stated:
        return stated
    return derive_disposition(
        status_category=category, is_mine=is_mine, has_assignee=has_assignee,
    )


#: The dispositions that REOPEN a closed task for everybody (D77 choice 3).
#: Only the ACTIONABLE ones: INBOX, NEXT and WAITING each say "somebody still
#: has to do this", and without the reopen the lane wins in
#: `effective_disposition`, so the member's "not done after all" snaps
#: straight back to DONE. CALENDAR is not stored — organize maps it to NEXT.
#:
#: ⚠️ SOMEDAY, REFERENCE and PROJECT do NOT reopen (F4, 2026-09-24). Filing a
#: finished task for later reading is a statement about MY list, not a claim
#: that the team's work is unfinished. The stated value is kept, and the
#: closed lane still reads DONE. A defer writes SOMEDAY, so a defer never
#: reopens either. DONE is the completion itself, and TRASH is my removal.
OPEN_DISPOSITIONS: frozenset[str] = frozenset({"INBOX", "NEXT", "WAITING"})


async def reopen_if_closed(
    db: Any, task: Any, email: str, disposition: str | None,
) -> dict[str, Any] | None:
    """Move a CLOSED task back to its project's first to-do lane when a member
    states an open disposition on it (D77). ``None`` when nothing moved.

    The one reopen, called by every overlay door: ``PATCH /tasks/{id}/personal``,
    the bulk ``personal`` action and organize. It goes through
    `apply_status_transition`, so the timeline records the move and
    `completed_at` is cleared, exactly as a board drag would.

    The lane is the first ``todo`` lane of the task's OWN status set. A set
    with no ``todo`` lane falls back to the first lane by position, and when
    that lane closes too the task stays where it is: the lane decides.

    ARC-2b (``one_projects_app.md`` §9b.6 rule 2). The reopen changes the
    status, and the status is project work. So a task in an archived project
    answers 409 with ``ARCHIVED_PROJECT_REFUSAL`` here, before the status
    write and before ``pm.task.status_changed``. An overlay write that
    reopens nothing never reaches the guard, so it stays open. The bulk
    ``personal`` act catches this 409 and names the task as failed.
    """
    if disposition not in OPEN_DISPOSITIONS:
        return None
    current = (await db.execute(
        text("SELECT category FROM pm_task_statuses WHERE id = CAST(:sid AS uuid)"),
        {"sid": str(task.status_id)},
    )).fetchone()
    if current is None or getattr(current, "category", None) not in CLOSING_CATEGORIES:
        return None
    from gateway.routes.projects.core import apply_status_transition

    owner = await status_owner_id(db, str(task.project_id))
    try:
        lane = await load_default_status(db, owner, "todo")
    except HTTPException:
        try:
            lane = await load_default_status(db, owner)
        except HTTPException:
            # No open lane in the set (task 1792). The task stays closed and
            # the overlay write still succeeds, as it did before.
            return None
    if getattr(lane, "category", None) in CLOSING_CATEGORIES:
        return None
    # ARC-2b: refuse before the write and before the event (docstring).
    await assert_task_project_open(db, task)
    moved = await apply_status_transition(db, task, str(lane.id), created_by=email)
    await emit("pm.task.status_changed", {
        "task_id": str(task.id), "from": moved["from"].name,
        "to": moved["to"].name, "to_category": moved["to"].category,
    })
    return moved


#: Overlay columns D77 and D78 retired, each with the shared column that
#: replaced it.
#: A write that names one is REFUSED (422), never dropped: a silently
#: discarded field reads exactly like a save that worked. The columns stay on
#: `pm_task_personal` until a later contract (R6).
RETIRED_OVERLAY_KEYS: dict[str, str] = {
    "time_estimate_mins": (
        "the estimate is the shared `pm_tasks.estimate_mins` since D77. Set "
        "`estimate_mins` through PATCH /projects/tasks/{id}."
    ),
    "important": (
        "the Important flag is the shared `pm_tasks.importance` since D78 "
        "(important means 2 or more). Set `importance` through "
        "PATCH /projects/tasks/{id}."
    ),
    "leveraged": (
        "Leveraged is the shared `pm_tasks.leveraged` since D78. Set "
        "`leveraged` through PATCH /projects/tasks/{id}."
    ),
}


# ── The personal project ────────────────────────────────────────────────────

async def _load_personal_project(db: Any, email: str) -> Any | None:
    """This member's personal ROOT — the inbox their captures land in.

    ⚠️ ``AND parent_project_id IS NULL`` is load-bearing since migration **191**.
    Before it, ``personal_owner`` was unique across every row so "the row with
    my address on it" and "my root" were the same question. They are not any
    more: the column now means *private to this person* at every depth, and a
    member's categories carry it too. Without the predicate this returns an
    arbitrary node of the tree — and the row it returns is used as a WRITE
    TARGET by :func:`ensure_personal_project` and :func:`capture`, so a quick
    capture would land in whichever category the planner happened to pick.

    Keyed on the email alone and NOT on the tenant, which is safe for exactly
    one reason and it is worth naming: D-MT-1 (a) makes `app_user.email`
    globally unique, so an email identifies one person in one organization. If
    D-MT-1 is ever revisited this lookup is one of the places that has to grow a
    tenant predicate — the project it returns is then used as a write target.
    """
    return (await db.execute(
        text(
            "SELECT * FROM pm_projects "
            "WHERE lower(personal_owner) = :who AND parent_project_id IS NULL"
        ),
        {"who": email},
    )).fetchone()


#: The four lanes a personal root starts with, in board order. One per
#: category, and one of them is Done: every status set keeps a Done status
#: (D79). `test_projects_done_guard.py` holds this seed to that rule.
PERSONAL_SEED_STATUSES: tuple[tuple[str, str], ...] = (
    ("Inbox", "backlog"),
    ("Next", "todo"),
    ("Doing", "in_progress"),
    ("Done", "done"),
)


#: The key and the predicate of ``uq_pm_projects_personal_root`` (migration
#: 191), as an ``ON CONFLICT`` target. Postgres refuses the insert when no
#: unique index matches, so a new index there must change this too.
PERSONAL_ROOT_KEY = (
    "(lower(personal_owner)) "
    "WHERE personal_owner IS NOT NULL AND parent_project_id IS NULL"
)


async def ensure_personal_project(db: Any, email: str) -> Any:
    """This member's personal project, created on first use.

    Two concurrent first captures make ONE project (task 6850). The unique
    index of :data:`PERSONAL_ROOT_KEY` decides the race. The loser waits in its
    insert until the winner ends. If the winner commits, the loser inserts
    nothing and reads the project again. The grant, the board and the lanes are
    there, because the winner commits them with the project. If the winner
    rolls back, the loser makes the project itself. No statement fails, so the
    transaction of the caller stays usable. The second read needs READ
    COMMITTED, the level of each caller. Fence: ``test_personal_project_race_r8.py``.

    It is an ordinary project — it gets statuses, a counter and a grant like any
    other. That is what makes a private todo a first-class task: the board, the
    timeline, automation and agent dispatch all work on it with no special case.
    """
    existing = await _load_personal_project(db, email)
    if existing is not None:
        return existing

    # WS-29a. A personal project is a ROOT project, so nothing upstream can
    # supply its tenant — this is the second (and last) place in the package
    # that decides one. Resolved from the directory rather than taken from a
    # `Visibility` because two of the three callers do not have one, and a
    # signature change would push the decision back out to them.
    organization_id = await require_organization_of(db, email)

    values = {
        "name": PERSONAL_PROJECT_NAME,
        "description": "Work only you can see. Tasks assigned to you from team "
                       "projects appear in My tasks without living here.",
        "personal_owner": email,
        "created_by": email,
        "source": "manual",
        "organization_id": organization_id,
        # A personal project is a ROOT, so it owns its statuses — the four
        # seeded below. Migration 196's CHECK refuses a root that owns nothing,
        # because a root has nothing above it to inherit from.
        "owns_statuses": True,
    }
    project = await insert_row(db, "pm_projects", values, unless=PERSONAL_ROOT_KEY)
    if project is None:
        winner = await _load_personal_project(db, email)
        if winner is not None:
            return winner
        # A row holds the key and this session cannot see it, such as a row of
        # another organization. The plain insert raises the true error.
        project = await insert_row(db, "pm_projects", values)
    project_id = str(project.id)
    await grant_personal_owner(db, project_id, email)
    await seed_order_board(db, project_id, email)
    # Ordered, and the order is the whole answer: a capture lands in the FIRST
    # lane. There is no `is_default` on a status any more (2026-09-06) — see
    # `core.load_default_status` — and "Inbox" leads because it is first.
    for position, (name, category) in enumerate(PERSONAL_SEED_STATUSES):
        await insert_row(db, "pm_task_statuses", {
            "project_id": project_id, "name": name, "category": category,
            "position": (position + 1) * 10,
        })
    return project


async def find_personal_child(
    db: Any, email: str, root: Any, name: str,
) -> Any | None:
    """A LIVE child of my root called ``name``, case-insensitively, or None.

    The one name-collision lookup. ``organize`` reuses a match;
    ``POST /my/areas`` refuses on one. An archived Area of the same name is
    not a match: it stays archived, and a new one may be minted beside it.
    """
    return (await db.execute(
        text(
            "SELECT * FROM pm_projects "
            "WHERE parent_project_id = CAST(:root AS uuid) "
            "  AND lower(personal_owner) = :who "
            "  AND lower(name) = :name AND archived_at IS NULL "
            "ORDER BY created_at LIMIT 1"
        ),
        {"root": str(root.id), "who": email, "name": name.strip().lower()},
    )).fetchone()


async def mint_personal_child(db: Any, email: str, root: Any, name: str) -> Any:
    """A CHILD of this member's personal root, private like the root.

    THE ONE minting path for a personal node below the root (WS-39 S6a and
    #391's Areas, reconciled 2026-09-23). Before it only
    :func:`ensure_personal_project` wrote ``personal_owner``, and only for a
    root. A child carries the owner too — since migration 191 the column
    means *private to this person* at every depth — so the team tree
    (``tree.py``, ``personal_owner IS NULL``) never lists it, and
    ``assert_move_keeps_privacy`` reads root and child as one private tree.

    ⚠️ **It INHERITS the root's lanes** (``owns_statuses`` false, migration
    196), and that is a decision rather than an omission. A member's private
    tree has ONE lane vocabulary — Inbox, Next, Doing, Done — so a task moved
    from the root into a child keeps its ``status_id`` and never passes
    through ``remap_one_status``, and a lane renamed on the root is renamed
    everywhere at once. A child that owned a copy of the set would be four
    more rows per Area and a remap on every move.

    It carries the owner's grant row, like the root: the grant is what the
    visibility model reads, and ``personal_owner`` is only the fast path.

    Does NOT check the name. Callers decide what a collision means:
    :func:`ensure_personal_child` reuses, ``create_my_area`` refuses.
    """
    clean = (name or "").strip()
    if not clean:
        raise HTTPException(status_code=422, detail="A project needs a name.")
    child = await insert_row(db, "pm_projects", {
        "name": clean,
        "personal_owner": email,
        "created_by": email,
        "source": "manual",
        "parent_project_id": str(root.id),
        # The tenant travels with the row (R5). Read off the root rather than
        # the directory: the root already decided it, and a second lookup is
        # a second chance to answer differently.
        "organization_id": getattr(root, "organization_id", None),
        "owns_statuses": False,
    })
    await grant_personal_owner(db, str(child.id), email)
    await seed_order_board(db, str(child.id), email)
    return child


async def ensure_personal_child(db: Any, email: str, name: str) -> Any:
    """Find or create, by name.

    Two clarifies into "Website redesign" share one Area rather than minting
    two, the way a folder named twice is one folder. The root is minted first
    if this is the member's first use of their tree.
    """
    clean = (name or "").strip()
    if not clean:
        raise HTTPException(status_code=422, detail="A project needs a name.")
    root = await ensure_personal_project(db, email)
    existing = await find_personal_child(db, email, root, clean)
    if existing is not None:
        return existing
    return await mint_personal_child(db, email, root, clean)


@router.get("/my/project")
async def get_my_project(user: UserContext = Depends(get_current_user)) -> dict:
    """My personal project, or 404 if I have never captured anything.

    H-444 gap 4: a dispatched run reads no personal project of its member,
    so a run gets the 404.
    """
    email = actor(user).lower()
    if getattr(user, "run_agent", None):
        raise HTTPException(status_code=404, detail="No personal project yet")
    async with _tenant_session() as db:
        row = await _load_personal_project(db, email)
        if row is None:
            raise HTTPException(status_code=404, detail="No personal project yet")
        return {"id": str(row.id), "name": row.name}


@router.post("/my/project", status_code=201)
async def create_my_project(user: UserContext = Depends(get_current_user)) -> dict:
    email = actor(user).lower()
    async with _tenant_session() as db:
        row = await ensure_personal_project(db, email)
        return {"id": str(row.id), "name": row.name}


@router.post("/my/tasks", status_code=201)
async def capture(
    payload: CaptureIn, user: UserContext = Depends(get_current_user),
) -> dict:
    """Quick capture — a thought into my personal project, assigned to me.

    GTD's first discipline is that capture must be frictionless, so this takes a
    title and nothing else is required: no project to choose, no status to pick.
    The task it creates is an ordinary ``pm_tasks`` row, which is what lets a
    captured thought later be moved into a team project without being recreated.
    """
    title = _clean_title(payload)
    _capture_overlay(payload)

    email = actor(user).lower()
    async with _tenant_session() as db:
        project = await ensure_personal_project(db, email)
        project_id = str(project.id)
        status = await load_default_status(db, project_id)
        overlay = _capture_overlay(payload)
        task = await create_personal_task(
            db, email, project_id, project_id, str(status.id), {
                "title": title,
                "description": payload.notes,
                "due_at": payload.due_at,
                "start_date": payload.start_date,
                # Task 6270: a dispatched run or a sandbox call stamps `agent`.
                "source": acting_task_source(user, "manual"),
            }, overlay)
        result = await task_row(db, await resolve_visibility(db, user), task)
    _log_filing(payload.filed)
    # WS-57 TR-5 — the captured title and notes, after the commit.
    await link_from_text(user, [(str(task.id), [(title, False, None), (payload.notes, True, None)])])
    return result


async def create_personal_task(
    db: Any, email: str, project_id: str, root_id: str, status_id: str,
    values: dict[str, Any], overlay: dict[str, Any] | None = None,
    *, announce: bool = True, actor: str | None = None,
) -> Any:
    """One `pm_tasks` row in the member's own tree, assigned to them.

    The one capture path. `POST /projects/my/tasks` calls it, and so does the
    AI seam's pm arm for every email and WhatsApp capture
    (`routes/projects/item_lens.py`). Four effects, one helper: the row, the
    assignee row (what the board's "mine" reads), the member's overlay when
    there is one, and the `pm.task.created` event the workflow engine binds
    triggers to (`routes/workflows/catalog.py`). A second capture site that
    forgot the event would create tasks no automation ever sees.

    `values` carries the task columns beside the ones this helper owns:
    `title`, `description`, `due_at`, `start_date`, `source`, `parent_task_id`,
    `origin`.

    **A capture states INBOX** (S8a, `task_manager_app.md` §13.5a decision 4).
    A row with no overlay DERIVES its disposition off the lane, and the
    personal root's first lane is `backlog`, so a fresh capture read as
    SOMEDAY: `/my/inbox?disposition=INBOX`, the browser's Inbox and
    `insight_counts` never showed it. The old store defaulted the column to
    INBOX. So when the caller states no disposition, the overlay row is
    written with `disposition = 'INBOX'` and `clarified_at` NULL — a stated
    inbox item until clarified. A SUBTASK (`parent_task_id` set) is a step,
    not a capture, and gets no default: `POST /projects/tasks` writes none
    either, and the two ways of adding a step must agree.

    **`announce=False` sends no `pm.task.created` event** (WS-AUTO AUTO-7b).
    The parked gate of a workflow run passes it (`routes/workflows/park.py`),
    with the human step of STU-E4. So does a task from a team chat
    (`routes/team_chats/my_day.py`): its title can hold what a private group
    said, and each member with Workflows reads the payload of a run. So does
    the park of a team channel write (`team_channels/acts.py`, FO-43c-2a).
    The gate's reason is a loop. Its task holds a question for the owner, and
    an event could start a workflow that parks and makes the next task, with
    no end. Every other caller keeps the default, and a source scan holds
    that. With no event, the `shell.cache.on_event` sink moves no My Day
    version, so the park calls `shell.cache.bump_member_safe` for the owner
    after its commit. Fence: `tests/unit/test_auto_park.py`.

    **`actor`** (STU-E4) names who acted when it is not the member: the
    `system:workflow:<id>` of D-PM-4. It stamps `assigned_by` and the
    "Captured" activity, and flags that activity `meta.automation`. It never
    stamps `created_by`: the member stays the creator of a task in their own
    tree, because `authority.may_move_task` and `may_delete_task` read the
    creator. Left out, each caller writes the member as before.
    """
    # WS-64. A capture is a NEW placement, so it is refused under an archived
    # Area (one `archived_at` read by id, since callers hold ids and no row).
    target = (await db.execute(
        text("SELECT name, archived_at FROM pm_projects WHERE id = CAST(:p AS uuid)"),
        {"p": project_id},
    )).fetchone()
    assert_project_open_for_writes(target)
    stated = dict(overlay or {})
    if stated.get("disposition") is None and not values.get("parent_task_id"):
        stated["disposition"] = "INBOX"
    overlay = stated or None
    if values.get("due_at"):
        values = {**values, "due_at": await stored_due(db, email, values["due_at"])}
    task = await insert_row(db, "pm_tasks", {
        "project_id": project_id,
        "root_project_id": root_id,
        "task_number": await next_task_number(db, root_id),
        "status_id": status_id,
        "created_by": email,
        **values,
    })
    task_id = str(task.id)
    await db.execute(
        text(
            "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by) "
            "VALUES (CAST(:tid AS uuid), :who, :by) "
            "ON CONFLICT (task_id, assignee) DO NOTHING"
        ),
        {"tid": task_id, "who": email, "by": actor or email},
    )
    if overlay:
        await _upsert_personal(db, task_id, email, overlay)
    await record_activity(
        db, activity_type="system", created_by=actor or email, task_id=task_id,
        body="Captured", automation=actor is not None,
    )
    if not announce:
        return task
    await emit("pm.task.created", {
        "task_id": task_id, "project_id": project_id,
        "title": str(values.get("title") or ""),
    })
    return task


def _capture_overlay(payload: CaptureIn) -> dict[str, Any] | None:
    """The overlay a capture states, or None. A 422 for a bad block, list or
    start date.

    Called once before the write, so a bad block refuses the capture before
    any row exists, and once more to build the overlay. A block makes the
    capture a scheduled task, not an inbox thought: it states NEXT, as a
    member who drags a block onto a task has clarified it (WS-47 WAC-4b).
    The order check is migration 187's CHECK, said as a 422 (the reason of
    ``_reject_impossible_block``). A capture has no stored row to merge.
    """
    overlay: dict[str, Any] = {}
    if payload.next_action or payload.context:
        overlay = {"next_action": payload.next_action, "context": payload.context}
    block = {k: v for k, v in (("scheduled_start", payload.scheduled_start),
                               ("scheduled_end", payload.scheduled_end)) if v}
    if block:
        parsed = coerce_write_values(block)
        start = _as_utc(parsed.get("scheduled_start"))
        end = _as_utc(parsed.get("scheduled_end"))
        if start is not None and end is not None and end <= start:
            raise HTTPException(
                status_code=422,
                detail=(
                    "scheduled_end must be after scheduled_start "
                    f"(got start={start.isoformat()}, end={end.isoformat()})."
                ),
            )
        overlay.update({k: _as_utc(v) for k, v in parsed.items()})
        overlay["disposition"] = "NEXT"
        overlay["clarified_at"] = now()
    if payload.disposition is not None:
        if payload.disposition not in ADD_DISPOSITIONS:
            raise HTTPException(
                status_code=422,
                detail=f"A new task takes one of these lists: {list(ADD_DISPOSITIONS)}.",
            )
        # A block is work with a time, so it stays NEXT.
        if not block:
            overlay["disposition"] = payload.disposition
            overlay["clarified_at"] = now()
    # The 422 of a malformed date, before any write.
    coerce_write_values({"start_date": payload.start_date})
    return overlay or None


def _clean_title(payload: CaptureIn) -> str:
    """The title, or the 422 a blank one earns — BEFORE any write."""
    title = (payload.title or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="A task needs a title.")
    return title


@router.post("/my/tasks/batch", status_code=201)
async def capture_batch(
    payload: BatchCaptureIn, user: UserContext = Depends(get_current_user),
) -> ListResponse:
    """Many captures, ONE transaction — the multi-line capture box.

    WS-39 S6a. All or nothing: a paste of twelve lines that lands seven is
    worse than one that lands none, because the person has to work out which
    seven. The shape is validated up front (a blank line is a 422 before any
    row is written), and a failure on any item rolls the rest back.

    Answers in ``/my/inbox``'s exact row shape, in the order sent, so the
    client swaps its optimistic rows by index.
    """
    items = payload.items or []
    if not items:
        raise HTTPException(status_code=422, detail="No tasks to capture.")
    if len(items) > MAX_BATCH:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_BATCH} tasks per batch; got {len(items)}.",
        )
    for item in items:
        _clean_title(item)
        _capture_overlay(item)

    email = actor(user).lower()
    async with _tenant_session() as db:
        project = await ensure_personal_project(db, email)
        project_id = str(project.id)
        status = await load_default_status(db, project_id)
        rows: list[dict[str, Any]] = []
        saved: list[tuple[str, list[Saved]]] = []
        for item in items:
            # The ONE capture path: `create_personal_task` owns the row, the
            # assignee, the overlay and the `pm.task.created` event.
            overlay = _capture_overlay(item)
            task = await create_personal_task(
                db, email, project_id, project_id, str(status.id), {
                    "title": _clean_title(item),
                    "description": item.notes,
                    "due_at": item.due_at,
                    "start_date": item.start_date,
                    # Task 6270: a dispatched run or a sandbox call stamps `agent`.
                    "source": acting_task_source(user, "manual"),
                }, overlay)
            rows.append(await _read_my_task(db, email, str(task.id)))
            saved.append((str(task.id), [(_clean_title(item), False, None), (item.notes, True, None)]))
        # Task 6656. Each task is in one root, the member's own project. So the
        # page is masked with one read, and not one for each task.
        for row in rows:
            row["root_project_id"], row["root_hidden"] = project_id, False
        await mask_task_roots(db, await resolve_visibility(db, user), rows)
    for item in items:
        _log_filing(item.filed)
    # WS-57 TR-5 — each captured title and its notes, after the commit.
    await link_from_text(user, saved)
    return ListResponse(rows=rows, total=len(rows))


# ── The overlay ─────────────────────────────────────────────────────────────

async def _upsert_personal(
    db: Any, task_id: str, email: str, values: dict[str, Any],
    *, focus: today_rule.FocusGuard | None = None,
) -> Any:
    """Write MY overlay row for a task. Never anybody else's.

    *focus* is the guard of a today's-focus mark (WS-MDC CC-2). Only
    :func:`mark_focus` passes it. The value of ``focus_on`` is then
    ``today_rule.focus_room_sql`` (``focus.sql``), so this ONE statement
    counts the marks of the day and writes the mark. A full day writes NULL,
    and the caller answers 409.
    """
    # D77's fence at the ONE writer. Every overlay write in the gateway —
    # the PATCH, bulk, organize, the planner, the AI seam — comes through
    # here, so a retired column cannot be written by a path the 422 in
    # `validate_overlay` does not see.
    retired = sorted(set(values) & set(RETIRED_OVERLAY_KEYS))
    if retired:
        raise ValueError(
            f"pm_task_personal: {retired} retired by D77/D78 — "
            + " ".join(RETIRED_OVERLAY_KEYS[k] for k in retired)
        )
    # CC-2's fence at the same writer: a mark is written under the cap only.
    # A clear (NULL) needs no guard.
    if values.get("focus_on") is not None and focus is None:
        raise ValueError(
            "pm_task_personal: a today's-focus mark is written only through "
            "personal.mark_focus, under the cap (today_rule.focus_room_sql)."
        )
    placeholders = {c: _placeholder(c) for c in values}
    binds = {"task_id": task_id, "member_email": email, **_bindable(values)}
    if focus is not None:
        placeholders["focus_on"] = focus.sql
        binds.update(focus.binds)
    columns = ["task_id", "member_email", *values]
    assignments = ", ".join(f"{c} = EXCLUDED.{c}" for c in values)
    # `pm_task_personal` has a COMPOSITE key, so the shared `update_row` helper
    # — which keys on `id` — cannot serve it; this upsert is written out.
    #
    # ⚠️ The placeholders and the binds go through the SHARED helpers rather
    # than being spelled inline, and migration 188 is why. This function used to
    # emit a bare `:{column}` for every value and bind through
    # `coerce_write_values`, which is correct for exactly as long as the overlay
    # holds no jsonb. `waiting_on` is jsonb, and it needs BOTH halves that the
    # inline form skips: `_placeholder` adds the `CAST(... AS jsonb)` without
    # which Postgres refuses to bind text to jsonb, and `_bindable` runs the
    # `json.dumps` without which a bare dict reaches asyncpg, which has no codec
    # for it. Using the seam means the next jsonb column on this table needs no
    # change here at all — which is the point of there being one seam.
    return (await db.execute(
        text(
            f"INSERT INTO pm_task_personal ({', '.join(columns)}) "
            f"VALUES (CAST(:task_id AS uuid), :member_email, "
            f"{', '.join(placeholders[c] for c in values)}) "
            f"ON CONFLICT (task_id, member_email) DO UPDATE "
            f"SET {assignments}, updated_at = now() "
            f"RETURNING *"
        ),
        binds,
    )).fetchone()


async def check_focus_on(db: Any, email: str, values: dict[str, Any]) -> date | None:
    """The member's mark of a PATCH, checked: the date of today, or ``None``.

    ⚠️ **Dark by org** (fix round 1, item 4). While ``TODAY_RULE_ORGS`` leaves
    the session's org out, a mark AND a clear answer 403 ``today_focus_off``,
    and nothing changes. This is the one check of the flag on a write, and
    the chat's ``focus`` reaches it through the same PATCH.

    ``focus_on`` takes the member's own today (``YYYY-MM-DD`` in the stored
    zone) or null. Any other value is a 422, so a mark of another day never
    lands. Absent from *values* reads as ``None``, and so does a clear.
    """
    if "focus_on" not in values:
        return None
    if not today_rule.today_rule_allowed(current_tenant()):
        raise HTTPException(
            status_code=403,
            detail={"error": today_rule.FOCUS_OFF, "message": today_rule.FOCUS_OFF_MESSAGE},
        )
    if values["focus_on"] is None:
        return None
    raw = str(values["focus_on"]).strip()
    today = local_date(await stored_zone(db, email), today_rule.clock())
    try:
        day = date.fromisoformat(raw) if len(raw) == 10 else None
    except ValueError:
        day = None
    if day != today:
        raise HTTPException(
            status_code=422,
            detail=(
                f"focus_on is your today ({today.isoformat()}) or null. A mark of "
                "today's focus holds for one day, so another date is refused."
            ),
        )
    return day


async def mark_focus(
    db: Any, vis: Visibility, task_id: str, email: str, day: date,
) -> None:
    """Mark *task_id* as one of the member's focus tasks for *day*, under the cap.

    WS-MDC CC-2 (D-MD-3). It takes the transaction lock of the org, the
    member and the day first (``today_rule.FOCUS_LOCK_SQL``), so two marks of
    one day never count at the same time. Then ONE statement counts the other
    marks, plus the One Thing with no mark, and writes the mark when the
    count is under the cap. The count reads only open tasks that the member
    can see (``today_rule.focus_count_sql``). A mark that the task holds
    already is kept. A full day answers 409 ``focus_cap_reached``, and the
    transaction rolls back. The member is the session's, and the cap is the
    member's own.
    """
    org = str(vis.organization_id or "")
    await db.execute(
        text(today_rule.FOCUS_LOCK_SQL),
        {"key": today_rule.focus_lock_key(org, email, day)},
    )
    cap = await today_rule.focus_cap_of(db, email)
    guard = today_rule.FocusGuard(vis=vis, task_id=task_id, day=day, cap=cap)
    row = await _upsert_personal(db, task_id, email, {"focus_on": day}, focus=guard)
    if row is None or getattr(row, "focus_on", None) != day:
        count = await today_rule.focus_count(db, vis, day)
        held = f"{cap} task" if cap == 1 else f"{cap} tasks"
        raise HTTPException(
            status_code=409,
            detail={
                "error": today_rule.FOCUS_CAP_REACHED,
                "message": (
                    f"Today's focus holds {held}, and it is full. Unmark one "
                    "first, then mark this task."
                ),
                "focus_cap": cap,
                "focus_count": count,
            },
        )


def _as_utc(value: Any) -> Any:
    """A naive instant is read as UTC; anything else is returned untouched.

    ⚠️ **This is what keeps a `datetime-local` input out of a 500.** The browser's
    `<input type="datetime-local">` submits `2026-08-25T10:00` — **no offset** —
    and `coerce_write_values` parses that to a NAIVE `datetime`, while the value
    read back from a `timestamptz` column is AWARE. Comparing the two raises
    ``TypeError: can't compare offset-naive and offset-aware datetimes``, which
    surfaces as a 500 on the calendar's most ordinary interaction — exactly the
    "client error reported as a server fault" that `_reject_impossible_block`
    exists to prevent, reintroduced one line below the fix.

    UTC is this package's existing convention for a naive instant, not a new
    rule: `filters.py::_instant`, `delta.py:414`, `custom_fields.py:194` and
    `recurrence.py:215` all say ``parsed if parsed.tzinfo else
    parsed.replace(tzinfo=UTC)``. Postgres would apply the SESSION TimeZone to a
    naive bind, so leaving it unstated makes the stored instant depend on a
    connection setting.
    """
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


async def _reject_impossible_block(
    db: Any, task_id: str, email: str, values: dict[str, Any],
) -> None:
    """422 when the overlay's block would end at or before it starts.

    Mirrors migration 187's `pm_task_personal_block_order_check` over the MERGED
    row (stored ∪ payload), because a partial PATCH cannot be judged on its own.
    A field explicitly sent as `null` clears the stored value, so `clean_payload`
    keeping it in `values` is load-bearing here: `"scheduled_end": None` must be
    read as "unset it", not as "leave it alone".
    """
    keys = ("scheduled_start", "scheduled_end")
    if not any(k in values for k in keys):
        return
    stored = (await db.execute(
        text(
            "SELECT scheduled_start, scheduled_end FROM pm_task_personal "
            "WHERE task_id = CAST(:task_id AS uuid) AND lower(member_email) = :who"
        ),
        {"task_id": task_id, "who": email},
    )).fetchone()

    merged = coerce_write_values({k: values[k] for k in keys if k in values})
    start = _as_utc(merged.get("scheduled_start",
                               getattr(stored, "scheduled_start", None)))
    end = _as_utc(merged.get("scheduled_end",
                             getattr(stored, "scheduled_end", None)))

    # Half-open is legal on purpose: a block with a start and no end is an
    # open-ended one, which the calendar renders as "started, still going".
    if start is not None and end is not None and end <= start:
        raise HTTPException(
            status_code=422,
            detail=(
                "scheduled_end must be after scheduled_start "
                f"(got start={start.isoformat()}, end={end.isoformat()})."
            ),
        )


async def _reject_waiting_without_since(
    db: Any, task_id: str, email: str, values: dict[str, Any],
) -> None:
    """422 when the overlay would say "waiting on somebody" since never.

    Mirrors migration 188's `pm_task_personal_waiting_since_check` over the
    MERGED row, for the same reason `_reject_impossible_block` does: a PATCH is
    partial, so whether `{"waiting_on": {...}}` alone is legal depends on
    whether a `delegated_at` is ALREADY STORED. Judged on the payload alone it
    would reach the constraint and surface as a 500 — the API blaming itself for
    the caller's omission.

    The rule is not bookkeeping. The Waiting-For view's whole job is
    who / what / **since when** (`task_manager_app.md` §6), and a row without
    the since-when renders as a chase with no age — which is precisely the
    column a person scans to decide whether to nudge.
    """
    keys = ("waiting_on", "delegated_at")
    if not any(k in values for k in keys):
        return
    stored = (await db.execute(
        text(
            "SELECT waiting_on, delegated_at FROM pm_task_personal "
            "WHERE task_id = CAST(:task_id AS uuid) AND lower(member_email) = :who"
        ),
        {"task_id": task_id, "who": email},
    )).fetchone()

    merged = coerce_write_values({k: values[k] for k in keys if k in values})
    who = merged.get("waiting_on", getattr(stored, "waiting_on", None))
    since = merged.get("delegated_at", getattr(stored, "delegated_at", None))

    # Clearing `waiting_on` is always legal — that is how a delegation resolves,
    # and it must not be blocked by the absence of a date it is removing.
    if who is not None and since is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "delegated_at is required when waiting_on is set — the "
                "Waiting on someone list is who / what / since-when, and a row with "
                "no since-when has no age to scan."
            ),
        )


def validate_overlay(values: dict[str, Any]) -> dict[str, Any]:
    """The two vocabulary checks every overlay write makes, or a 422.

    One function because there are now three writers — ``set_personal``, the
    bulk ``personal`` action and ``organize`` — and three copies of a
    vocabulary check is how one of them accepts a word the others refuse.
    """
    if values.get("disposition") is not None and values["disposition"] not in DISPOSITIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown disposition. One of: {list(DISPOSITIONS)}.",
        )
    if values.get("energy") is not None and values["energy"] not in ENERGIES:
        raise HTTPException(
            status_code=422, detail=f"Unknown energy. One of: {list(ENERGIES)}.",
        )
    retired = sorted(set(values) & set(RETIRED_OVERLAY_KEYS))
    if retired:
        raise HTTPException(
            status_code=422,
            detail=" ".join(RETIRED_OVERLAY_KEYS[k] for k in retired),
        )
    return values


@router.patch("/tasks/{task_id}/personal")
async def set_personal(
    task_id: str, payload: PersonalIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Set my overlay on a task.

    Writes **only** to ``pm_task_personal``. It cannot touch the task's shared
    columns — a member filing something as SOMEDAY must not move it on the
    team's board — which is the structural half of "the overlay is never
    clobbered", now true in both directions.
    """
    values = validate_overlay(clean_payload(payload))

    email = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # Seeing the task is the floor. Assignment already satisfies it
        # (`load_visible_task`), so a task delegated across a Center boundary is
        # triageable by the person asked to do it — which is the case that would
        # otherwise be unusable.
        task = await load_visible_task(db, vis, task_id)

        # ── The block must still be a block AFTER the merge ─────────────────
        #
        # Migration 187's CHECK refuses `scheduled_end <= scheduled_start`, and
        # the database is right to. But a PATCH is partial: a caller may send
        # only `scheduled_end`, and whether that is legal depends on the start
        # ALREADY STORED. Validating just the payload would let that request
        # through to the constraint and surface a 500 for what is a 422 — a
        # client error reported as a server fault, on the calendar's most
        # ordinary interaction (drag the bottom edge of a block).
        #
        # So the merged pair is what is checked. One extra read on a write path,
        # in exchange for the API telling the truth about whose fault it is.
        await _reject_impossible_block(db, task_id, email, values)
        await _reject_waiting_without_since(db, task_id, email, values)
        # WS-MDC CC-2: a mark of today's focus, under the cap, BEFORE any
        # write that emits an event. A refused mark (409) rolls the whole
        # PATCH back. A clear (null) rides with the other values.
        day = await check_focus_on(db, email, values)
        if day is not None:
            values.pop("focus_on")
            await mark_focus(db, vis, task_id, email, day)

        # Triage is recorded even when nothing changed: "when did I last look at
        # this" is the Weekly Review's question, and a no-op PATCH is still a
        # member looking at it.
        values["clarified_at"] = now()
        # D77 — INBOX, NEXT or WAITING on a closed task reopens it for the board.
        # ARC-2b: in an archived project the reopen answers 409, and the
        # overlay is not written either.
        await reopen_if_closed(db, task, email, values.get("disposition"))
        row = await _upsert_personal(db, task_id, email, values)
        out = _personal_to_dict(row)
    # WS-58 MD-5a — after the commit. A disposition, a defer or a block moves
    # the member's My Day, and this write emits no `pm.*` event.
    await bump_my_day(user.organization_id, email)
    return out


async def bump_my_day(organization_id: Any, email: str) -> None:
    """Move one member's My Day version (``my_day_feed.md`` §8.4 item 5).

    For a write of the member's own view that emits no ``pm.*`` event. It
    does nothing with ``MY_DAY_CACHE`` off, and it never raises. The import
    is local, because the shell package imports this module."""
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member(organization_id, email)


def _iso(row: Any, field: str) -> str | None:
    """An instant column as ISO-8601, or None. Written once because the block
    added six of them and six inline conditionals is how one gets it wrong."""
    value = getattr(row, field, None)
    return value.isoformat() if value is not None else None


def _personal_to_dict(row: Any) -> dict[str, Any]:
    return {
        "task_id": str(getattr(row, "task_id", "")),
        "disposition": getattr(row, "disposition", None),
        "next_action": getattr(row, "next_action", None),
        "context": getattr(row, "context", None),
        "energy": getattr(row, "energy", None),
        # D77: no `time_estimate_mins` here. The column is still on the row
        # (R6) and is not read any more.
        "is_two_minute": bool(getattr(row, "is_two_minute", False)),
        "defer_until": _iso(row, "defer_until"),
        # The block. ⚠️ `flexible` and `is_hard_date` are passed through as
        # tri-state (None / True / False) rather than coerced with `bool()`:
        # None means "never stated" and collapsing it to False here would erase
        # the distinction migration 187 keeps a nullable column to preserve.
        "scheduled_start": _iso(row, "scheduled_start"),
        "scheduled_end": _iso(row, "scheduled_end"),
        "flexible": getattr(row, "flexible", None),
        "is_hard_date": getattr(row, "is_hard_date", None),
        "actual_start": _iso(row, "actual_start"),
        "actual_end": _iso(row, "actual_end"),
        # ── The rank flags (188). Same tri-state rule as `flexible` above.
        # D78: no `important` or `leveraged` here. They are shared facts on
        # the task, and the overlay columns are not read any more (R6).
        "deep_work": getattr(row, "deep_work", None),
        "kept_mine": getattr(row, "kept_mine", None),
        "sort_key": getattr(row, "sort_key", None),
        # ── Waiting-For (188). `waiting_on` goes through `from_jsonb` because
        # bare `text()` over asyncpg hands jsonb back as a STRING — there is no
        # declared column type to decode against — and a client typed `dict`
        # would otherwise receive '{"email": "..."}' as text.
        "waiting_on": from_jsonb(getattr(row, "waiting_on", None)),
        "delegated_at": _iso(row, "delegated_at"),
        "expected_by": _iso(row, "expected_by"),
        "last_nudged_at": _iso(row, "last_nudged_at"),
        # Written since 147 (on every triage), projected since now. It was
        # collecting a real value that no caller could read — the Weekly
        # Review's "when did I last look at this" had no way to ask.
        "clarified_at": _iso(row, "clarified_at"),
        # WS-MDC CC-2 (507): my mark of today's focus, a date or None.
        "focus_on": _iso(row, "focus_on"),
    }


#: Overlay columns that are passed through EXACTLY as stored — tri-state, never
#: coerced. NULL means "this member has never stated it", which is a different
#: answer from `false`/`0` and is the one the triage nudge looks for.
_OVERLAY_PASSTHROUGH = (
    "next_action", "context", "energy",
    "flexible", "is_hard_date",
    "deep_work", "kept_mine", "sort_key",
)

#: Overlay instants. Rendered ISO-8601, or None.
_OVERLAY_INSTANTS = (
    "scheduled_start", "scheduled_end", "actual_start", "actual_end",
    "defer_until", "delegated_at", "expected_by", "last_nudged_at",
    "clarified_at",
)


def _apply_overlay(task: dict[str, Any], row: Any) -> None:
    """Copy THIS member's overlay off a `_MY_TASKS_SQL` row onto the task dict.

    Written as one function because `my_inbox` and `my_calendar` had grown two
    copies of the same fifteen lines, and the failure mode of that duplication
    is not hypothetical: it is silent, and it is one-sided. A field added to the
    list projection but not the calendar projection produces a calendar where
    that field is simply absent — no error, no 500, just a flag that never
    arrives — and the hermetic fake agrees, because a fake answers `None` for a
    column nobody selected. Migration 188 adds nine at once, which is nine
    chances to make that mistake twice.

    Both callers project the SAME overlay on purpose. The two surfaces disagree
    about which rows they want — a window versus an inbox — never about what a
    task looks like once chosen, and one shape means the client needs one mapper
    rather than two that drift.
    """
    for field in _OVERLAY_PASSTHROUGH:
        task[field] = getattr(row, f"p_{field}", None)
    for field in _OVERLAY_INSTANTS:
        value = getattr(row, f"p_{field}", None)
        task[field] = value.isoformat() if value is not None else None
    # `is_two_minute` is the one deliberate exception to the tri-state rule: it
    # is a "did the 2-minute rule fire" marker with no meaningful unset state,
    # and it read as a plain bool before 188. Kept that way rather than widened
    # in passing — a wire-shape change is not a free rider on a column add.
    task["is_two_minute"] = bool(getattr(row, "p_is_two_minute", False))
    # WS-MDC CC-2 (507): my mark of today's focus, a date or None. The chat's
    # card reads it as the value before a change.
    focus = getattr(row, "p_focus_on", None)
    task["focus_on"] = focus.isoformat() if focus is not None else None
    # D78 — the matrix inputs are SHARED facts on the task, not the overlay.
    # `important` keeps its tri-state: NULL `importance` means nobody judged
    # the task, and the triage nudge looks for that. `importance` stays on
    # the wire beside it, from `t.*`.
    task["important"] = important_from_importance(getattr(row, "importance", None))
    task["leveraged"] = bool(getattr(row, "leveraged", None))
    # D77 — who I wait on is DERIVED, not copied off the overlay. See
    # :func:`waiting_on_for`. `_project_task` blanks it when the effective
    # disposition is not WAITING.
    task["waiting_on"] = waiting_on_for(
        getattr(row, "other_assignees", None),
        from_jsonb(getattr(row, "p_waiting_on", None)),
    )


def waiting_on_for(others: Any, stored: Any) -> dict[str, Any] | None:
    """Who a WAITING task waits on (D77): its CURRENT assignees minus me.

    Before D77 this was the overlay's `waiting_on`, a copy made at delegation
    time. Reassign the task in Projects and my Waiting-For list and the Nudge
    still named the old person. The assignees are the fact, so they win.

    ``others`` is the task's assignees other than the member, in assignment
    order (`_MY_TASKS_SQL`'s ``other_assignees``). The first one is who the
    card names.

    The stored record is used in exactly two ways, and neither is a second
    answer about the work:

    * **as a LABEL**, when it names the same address — the delegator typed
      "Bob Smith", and the assignee row holds only the address;
    * **as the whole answer when nobody else is assigned.** A task in my own
      tree cannot carry a colleague (D62), so a chase there is an outside
      person — an email correspondent, a vendor — who is on no assignee row.
      The overlay is the only place that fact lives.
    """
    rest = [str(a) for a in (others or []) if a]
    if not rest:
        return stored or None
    who = rest[0]
    name = who
    if isinstance(stored, dict) and str(stored.get("email") or "").lower() == who.lower():
        name = str(stored.get("name") or who)
    return {"name": name, "email": who}


# ── The inbox ───────────────────────────────────────────────────────────────

#: **The membership + tenancy skeleton, defined once.**
#:
#: Split out of ``_MY_TASKS_SQL`` for WS-39 S3a-client slice 2, when the day
#: planner became a second reader of "which tasks are this member's". It is the
#: FROM/JOIN/WHERE half only, so a caller supplies its own SELECT list and gets
#: the same answer to the only question that must never have two answers.
#:
#: ⚠️ Two clauses here are load-bearing and neither is obvious:
#:
#: * ``t.organization_id = :vis_org`` sits ABOVE both arms (WS-29b). The first
#:   arm reaches tasks by matching a bare, unvalidated email, so without it
#:   another organization can place a row in this member's list by typing their
#:   address. The GRANT clause is deliberately absent — the tenant is not.
#: * the personal-project arm keeps a task I captured and then unassigned. Drop
#:   it and clearing my own name off a private todo makes it vanish from the
#:   only place it exists.
#: * the WAITING arm (WS-39 S6a, 2026-09-23) keeps a task I delegated AWAY.
#:   Delegating replaces the assignee with the person doing the work, so the
#:   first arm stops matching the moment I hand it over — and a team task I
#:   was waiting on vanished from the only list that exists to chase it.
#:   Measured as a 404 on `organize`'s read-back; `lensDelegateItem` had the
#:   same hole. The chase is mine until my overlay stops saying so.
#:
#:   ⚠️ **BOUNDED by my grant closure, and the bound is the rule: the overlay
#:   may NARROW a grant, never WIDEN one.** An overlay row is a thing the
#:   member writes for themselves, and an unbounded arm would be a read grant
#:   no revocation reaches — remove Alice from a group and from every task,
#:   and her WAITING rows would keep the team's work in her inbox, her
#:   calendar and her read-back. So the arm carries the closure the write side
#:   checks (`Visibility.project_clause`, `_VISIBLE_PROJECTS_SQL`) on the
#:   task's ROOT. The closure is the member's own grants whoever they are:
#:   `data:org:read` widens the BOARD, not a member's private list.
#:   Consequence, accepted and recorded in `my_tasks_cutover.md` §5 S6a: a
#:   member who reached a task by assignment ALONE and delegates it loses it
#:   from their lists, because they hold no grant to keep it by.
#:
#: ⚠️ **A task of an ARCHIVED project is not in these lists** (WS-64). The
#: project filter rides the same ``:archived`` bind as the task filter, so the
#: archive view, which asks for archived rows, still sees them.
#:
#: ⚠️ **An OPEN task of a FINISHED project is not in these lists** (§9.8.5,
#: ``core.on_lists_clause``). ``:finished`` true keeps it. It is a bind of its
#: own, because the read of one task must answer for a finished project and
#: must still refuse an archived one (``item_lens.fetch_item``).
#:
#: Binds: ``:who`` (lower-cased email), ``:vis_org``, ``:archived``, ``:finished``, and the
#: closure's ``:vis_email`` and ``:vis_groups``. :func:`my_tasks_binds` is
#: the one place they are assembled, so a composer cannot forget one — a
#: missing bind raises at the seam before a row is returned (the R7 fence
#: the ``:archived`` note below describes).
MY_TASKS_FROM = """
FROM pm_tasks t
JOIN pm_task_statuses s ON s.id = t.status_id
LEFT JOIN pm_task_personal p
       ON p.task_id = t.id AND lower(p.member_email) = :who
LEFT JOIN pm_projects proj ON proj.id = t.project_id
WHERE (t.archived_at IS NULL OR CAST(:archived AS boolean))
  AND (proj.archived_at IS NULL OR CAST(:archived AS boolean))
  AND (CAST(:finished AS boolean) OR """ + on_lists_clause("t") + """)
  AND t.organization_id = CAST(:vis_org AS uuid)
  AND """ + mine_clause("t") + """
"""


async def my_tasks_binds(
    db: Any, who: str, *, archived: bool, finished: bool | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Every bind ``MY_TASKS_FROM`` needs, assembled once.

    ``who`` is the member. The tenant and the grant closure are resolved from
    the directory, never taken from a request. Every composer of the fragment
    — the inbox, the single read, the calendar, the planner's ``_LensSource``
    and the AI seam's ``_PmLens`` — binds through here, so the WAITING arm's
    closure cannot be left half-bound by one of them.

    The closure is the member's OWN grants and groups. ``resolve_visibility``
    would answer ``unrestricted`` for a ``data:org:read`` holder and drop the
    groups; that permission widens the board, and a member's private list is
    not the board (the fragment's docstring).

    ``finished`` keeps the open tasks of a finished project. With none it
    takes the value of ``archived``: the archive view and the read-back of one
    task show them, and each live list does not.
    """
    # WS-64 OP-11: `core.mine_binds` is the one assembler of the binds of
    # `core.mine_clause`, which the arms of the fragment are.
    return {
        **await mine_binds(db, who), "archived": archived,
        "finished": archived if finished is None else finished, **extra,
    }


#: D-PM-38 — which children the roll-up counts. The same two rules the Projects
#: chip applies (`filters._SUBTASK_COUNTS_SQL`): the child is not archived, and
#: the member can see it. Until 2026-09-26 this counted every child, so a
#: subtask in a project the member holds no grant on still showed in the count.
#:
#: The grant closure is the MEMBER'S OWN (`my_tasks_binds` binds `:vis_email`,
#: `:vis_groups` and `:vis_org`), for the reason `MY_TASKS_FROM` gives:
#: `data:org:read` widens the board, not a member's private list. The clause is
#: `core.task_visibility_clause` itself, never a copy, on the alias `c`.
_CHILD_VISIBLE = task_visibility_clause(
    Visibility(unrestricted=False, email="", groups=()), "c",
)
_CLOSED_LITERAL = ", ".join(f"'{c}'" for c in sorted(CLOSING_CATEGORIES))

async def attach_my_parents(
    db: Any, binds: dict[str, Any], items: list[dict[str, Any]],
    vis: Visibility | None = None,
) -> list[dict[str, Any]]:
    """D-PM-38 — "↳ Parent" on each My Tasks row, under the member's grants.

    My Tasks shows every subtask once, as its own row, so each one names its
    parent. The visibility is built from the binds ``my_tasks_binds``
    assembled, which are the member's own grants and never request input. A
    parent the member cannot see comes back as ``{hidden: True}``, with no
    title.
    """
    # H-444 gap 4: *vis* is `core.run_visibility` of a dispatched run. A
    # parent out of the run's reach then comes back hidden, with no title.
    if vis is None:
        vis = Visibility(
            unrestricted=False,
            email=str(binds.get("vis_email") or ""),
            groups=tuple(binds.get("vis_groups") or ()),
            organization_id=binds.get("vis_org"),
        )
    return await attach_parent_context(db, vis, items)


#: My work: everything assigned to me, plus everything in my personal project.
#:
#: The second arm matters — a task I captured and then unassigned is still mine
#: to see; without it, clearing my own name off a private todo would make it
#: vanish from the only place it exists.
#:
#: ⚠️ **``:archived`` is a REQUIRED bind, deliberately.** The archived filter used
#: to be a literal here, which meant the Archive view had no source at all. It
#: could have been made optional by defaulting to "active only" — but a caller
#: who forgets an optional filter leaks archived rows into a live list SILENTLY,
#: and this SQL is the one place in the app where "everything assigned to me"
#: is computed. Left as a bind with no default, SQLAlchemy raises
#: ``StatementError: A value is required for bind parameter 'archived'`` on the
#: first request — loud, at the seam, before any row is returned. That is the
#: fence (R7): there is no test to forget, because the query cannot run.
#:
#: ⚠️ ``t.organization_id = :vis_org`` is composed ABOVE both arms (WS-29b), for
#: the same reason as ``me.assigned_to_me``: the first arm reaches tasks by
#: matching a bare, unvalidated email, so without it another organization can
#: place a row in this member's inbox by typing their address. The GRANT clause
#: is still deliberately absent — the tenant is not.
_MY_TASKS_SQL = """
SELECT t.*,
       s.category           AS status_category,
       p.disposition        AS p_disposition,
       p.next_action        AS p_next_action,
       p.context            AS p_context,
       p.energy             AS p_energy,
       p.is_two_minute      AS p_is_two_minute,
       p.defer_until        AS p_defer_until,
       p.scheduled_start    AS p_scheduled_start,
       p.scheduled_end      AS p_scheduled_end,
       p.flexible           AS p_flexible,
       p.is_hard_date       AS p_is_hard_date,
       p.actual_start       AS p_actual_start,
       p.actual_end         AS p_actual_end,
       p.deep_work          AS p_deep_work,
       p.kept_mine          AS p_kept_mine,
       p.sort_key           AS p_sort_key,
       p.waiting_on         AS p_waiting_on,
       p.delegated_at       AS p_delegated_at,
       p.expected_by        AS p_expected_by,
       p.last_nudged_at     AS p_last_nudged_at,
       p.clarified_at       AS p_clarified_at,
       p.focus_on           AS p_focus_on,
       s.name               AS workflow_stage,
       -- The lane's own colour, so My Tasks draws a custom-coloured lane in
       -- the colour its Projects board draws it (AGENTS.md rule 5).
       s.color              AS status_color,
       -- Each tag's registry colour, keyed by lower(name). The task's root
       -- vocabulary: root-local rows shadow org-wide rows, the rule
       -- `tags.load_registry_rows` applies. Both arms are anchored to the
       -- task's own root and tenant, so no second tenant's vocabulary joins.
       (SELECT jsonb_object_agg(k.lname, k.color)
          FROM (SELECT DISTINCT ON (lower(g.name))
                       lower(g.name) AS lname, g.color
                  FROM pm_tags g
                 WHERE lower(g.name) IN (SELECT lower(x) FROM unnest(t.tags) x)
                   AND (g.project_id = t.root_project_id
                        OR (g.project_id IS NULL
                            AND g.organization_id = t.organization_id))
                 ORDER BY lower(g.name), (g.project_id IS NULL)) k)
                            AS tag_colors,
       proj.name            AS project_name,
       (SELECT count(*) FROM pm_tasks c
         WHERE c.parent_task_id = t.id AND c.archived_at IS NULL
           AND """ + _CHILD_VISIBLE + """)
                            AS subtask_count,
       -- D-PM-38: the "done" half of the chip, so My Tasks can draw
       -- "done/total" as Projects does. Done means the status CATEGORY is
       -- closed, the rule `relations.subtask_progress` applies.
       (SELECT count(*) FROM pm_tasks c
          JOIN pm_task_statuses cs ON cs.id = c.status_id
         WHERE c.parent_task_id = t.id AND c.archived_at IS NULL
           AND cs.category IN (""" + _CLOSED_LITERAL + """)
           AND """ + _CHILD_VISIBLE + """)
                            AS subtask_done,
       (SELECT count(*) FROM pm_task_assignees a2 WHERE a2.task_id = t.id)
                            AS assignee_count,
       EXISTS (SELECT 1 FROM pm_task_assignees a3
               WHERE a3.task_id = t.id AND lower(a3.assignee) = :who)
                            AS is_mine,
       -- D77: who a WAITING task waits on is its assignees minus me,
       -- in assignment order (`waiting_on_for`).
       ARRAY(SELECT a5.assignee FROM pm_task_assignees a5
              WHERE a5.task_id = t.id AND lower(a5.assignee) <> :who
              ORDER BY a5.assigned_at, a5.assignee)
                            AS other_assignees
""" + MY_TASKS_FROM

#: The inbox's order, and it is not cosmetic. `my_inbox` pages in Python over
#: the rows this query returns, and an unordered SELECT may answer two
#: consecutive page requests in two orders — a row twice, another never, and
#: no error anywhere. The rule is the one `tasks/lib/ordering.ts` applies:
#: hand-ranked rows first, newest next, and the id so two rows created in
#: the same instant still have one order (S8a).
_INBOX_ORDER = " ORDER BY p.sort_key ASC NULLS LAST, t.created_at DESC, t.id"


def _project_task(row: Any) -> tuple[dict[str, Any], str]:
    """One ``_MY_TASKS_SQL`` row → the wire task, plus its EFFECTIVE disposition.

    Extracted for the reason `_apply_overlay` was: there were two copies of
    this loop body, WS-39 S3a-client needed a third (the single-task read), and
    the failure mode of the duplication is silent and one-sided — a fact added
    to the list projection but not the calendar's produces a calendar where
    that fact is simply absent. No error, no 500, and the hermetic fake agrees,
    because a fake answers ``None`` for a column nobody selected.

    Three of the four facts set here are NEW to the wire in this slice, and each
    one was measured absent rather than assumed:

    * ``is_mine`` — computed by the SQL since WS-27e and then dropped on the
      floor, because ``TaskModel`` has no such field and ``row_to_dict`` copies
      only model fields. The Tasks client reads ``raw.is_mine ?? true``, so
      every task another member owns would have rendered as the caller's own.
    * ``workflow_stage`` — the team's board column (§13.4a). The status *id* was
      on the wire; the NAME, which is the only part a human reads, was not.
    * ``subtask_count`` — the roll-up badge. Counted over non-archived children
      so archiving a subtask decrements it, which is what the badge claims.

    ``is_triaged`` was already on the inbox's wire and is now on all three, for
    the one-shape reason above.

    ⚠️ It holds the REAL root, because it has no session to read with. Each
    caller passes its rows to ``core.mask_task_roots``, or to
    ``core.drop_task_roots`` for a feed (task 6656). Fence:
    ``test_task_root_mask_coverage.py``.
    """
    effective = effective_disposition(
        getattr(row, "p_disposition", None),
        status_category=getattr(row, "status_category", None),
        is_mine=bool(getattr(row, "is_mine", False)),
        has_assignee=int(getattr(row, "assignee_count", 0) or 0) > 0,
    )
    task = row_to_dict(row, TaskModel)
    task["disposition"] = effective
    # Whether the member has actually triaged it — the Weekly Review reads this,
    # and it is the distinction a stored default would have destroyed.
    task["is_triaged"] = getattr(row, "p_disposition", None) is not None
    task["is_mine"] = bool(getattr(row, "is_mine", False))
    task["workflow_stage"] = getattr(row, "workflow_stage", None)
    # The MAPPED half of the status, and the only half two projects share.
    # `workflow_stage` is the project's own name for the lane — "IN PROCESS" in
    # one space, "Building" in another — so a personal list spanning projects
    # cannot group by it without inventing a group per space. The category is
    # the vocabulary both spaces key off, and this query has selected it since
    # WS-39 for `derive_disposition` (line 702) and then dropped it on the
    # floor: `row_to_dict` copies model fields only, and `TaskModel` has no
    # such field. Owner directive 2026-09-03 — Tasks sees the mapped status.
    task["status_category"] = getattr(row, "status_category", None)
    task["subtask_count"] = int(getattr(row, "subtask_count", 0) or 0)
    task["subtask_done"] = int(getattr(row, "subtask_done", 0) or 0)
    # The lane's stored colour and each tag's registry colour. My Tasks
    # passes both through `statusAccent`, the path Projects draws them by.
    # Without them a custom-coloured lane drew two colours in two apps, and
    # every My Tasks tag drew grey.
    task["status_color"] = getattr(row, "status_color", None)
    task["tag_colors"] = from_jsonb(getattr(row, "tag_colors", None)) or {}
    # S6e — the project's NAME beside its id. A member reached by assignment
    # alone may hold no grant on the project, so `/projects/nodes` cannot be
    # relied on to name it for them. The join is already here.
    task["project_name"] = getattr(row, "project_name", None)
    # Where the task came from (`pm_tasks.origin`, migration 211): an email
    # capture names its sender. `TaskModel` has no such field, so the column
    # rode in `t.*` and fell on the floor. One projection here serves the
    # inbox, the calendar and the single read alike (S8a).
    # ⚠️ Task 5134 (D-EM-4): an email origin leaves here as {"kind": "email"}
    # only, so a member who does not own the mailbox reads no mail detail.
    # A route that shows the owner the full origin calls
    # `reveal_owned_origins` on its page. Fences:
    # tests/unit/test_my_task_email_origin_r8.py, test_my_task_email_origin.py.
    task["origin"] = public_origin(getattr(row, "origin", None))
    _apply_overlay(task, row)
    if effective != "WAITING":
        # A task I no longer wait on names nobody, even when the overlay
        # still holds the delegation record (history, R6).
        task["waiting_on"] = None
    return task, effective


#: "I have never looked at this" — no STATED disposition of mine (no overlay
#: row, or a row with ``disposition`` NULL) — AND it came from a company
#: board. Triage is a disposition write, which Clarify always makes. A
#: context, an estimate or a planner block (``apply_blocks`` upserts the
#: scheduled block onto the same row) is not a triage: the member may never
#: have seen who put the task there. A capture in my own tree is not "from
#: Projects" either. One spelling, shared by the route and the live check
#: (`tests/live/live_ws39_s6e.py`), so the two cannot drift.
#:
#: A READY agent task is never untriaged (D170 amendment, PJP-14): the one
#: rule is `mine.READY_AGENT_SQL`, twin of `mine.is_ready_agent_task`.
UNTRIAGED_CLAUSE = (
    "(p.task_id IS NULL OR p.disposition IS NULL) AND proj.personal_owner IS NULL"
    " AND NOT COALESCE(" + READY_AGENT_SQL + ", false)"
)

#: "Not yet" — hidden from my inbox until the LATER of my own defer date and
#: the work's shared start date (D77). `start_date` is a DATE, so a task
#: starting today is in today's list.
#:
#: ⚠️ **"Today" is the MEMBER's date, bound as ``:today``** (F5, 2026-09-24).
#: The first build compared with the database's `current_date`, which is
#: UTC. The client's `isTickled` reads the member's local date, so for five
#: and a half hours every evening in India the two disagreed about a task
#: starting tomorrow. :func:`member_today` computes the bind from the
#: member's stored timezone. One spelling, shared by the route and
#: `tests/live/live_ws39_s6f.py`.
DEFERRED_CLAUSE = (
    "(p.defer_until IS NULL OR p.defer_until <= now())"
    " AND (t.start_date IS NULL OR t.start_date <= CAST(:today AS date))"
)


async def stored_zone(db: Any, email: str) -> str | None:
    """`user_settings.timezone` for the member as stored, or ``None`` when the
    member has no settings row. The one read of the member's zone, which
    :func:`member_today` and ``GET /projects/my/today`` share.

    ⚠️ It reads the row of the BOUND tenant (WS-58 MD-3c fix round 1). A
    member has one row for each organization since migration 239. RLS
    holds the gateway role ``acb_app`` in production (measured 2026-10-16),
    and the predicate is defence in depth: it names the session's tenant, as
    ``tasks.settings._load`` does. Each caller reads
    inside a tenant session, and an unbound session reads no row (UTC).

    ⚠️ The address matches in any case (RX-5). A row keys on the session's
    spelling, and a caller here holds the lower case. An exact match read a
    mixed-case row as no row, so a member's own zone read as UTC."""
    from gateway.routes.tasks.settings import _BOUND_ORG, ANY_CASE_MATCH

    row = (await db.execute(
        text(f"SELECT timezone FROM user_settings WHERE organization_id = {_BOUND_ORG}"
             + ANY_CASE_MATCH),
        {"uid": email},
    )).fetchone()
    return None if row is None else getattr(row, "timezone", None)


async def member_today(db: Any, email: str, at: datetime | None = None) -> date:
    """The member's own date now (F5): `user_settings.timezone`, the zone the
    client stores for itself (`taskStore.hydrate`, `CalendarView`). A member
    with no row reads as UTC."""
    return local_date(await stored_zone(db, email), at or datetime.now(UTC))


async def member_day_start(db: Any, email: str, at: datetime | None = None) -> datetime:
    """The instant that the member's own today started. Bind it as
    ``:day_start`` for ``due_day.overdue_sql``, so a statement holds the one
    rule of late work, in the zone of the member who reads it (RX-5)."""
    return day_start(await stored_zone(db, email), at or datetime.now(UTC))


async def stored_due(db: Any, email: str, value: Any) -> Any:
    """What ``pm_tasks.due_at`` stores for *value*, the due value of a write.

    The ONE seam of a date-only due (RX-5). A chat tool sends ``2026-11-02``,
    and a bare parse gives midnight UTC, which is the day before in a zone
    west of UTC. So a date with no time becomes noon of that date in *email*'s
    zone, the instant that the client sends for the same pick. Any other value
    stays as it came: a date and a time keep their offset, and a malformed
    value still reaches the 422 of ``coerce_write_values``. Only a date-only
    value costs the read of the zone.
    """
    day = date_only(value)
    return value if day is None else noon_of(day, await stored_zone(db, email))


@router.get("/my/today")
async def my_today(
    user: UserContext = Depends(get_current_user), with_tasks: bool = False,
) -> dict[str, Any]:
    """My own date, and my zone (WS-46 P7, `projects_agent_parity.md` §8.1
    item 4). With ``with_tasks=true``, also my Today set (WS-MDC CC-2).

    The browser knows the member's zone, and a chat tool does not. Before this
    read, a weekly rule with no day took today's weekday in UTC, which is the
    wrong day for five and a half hours every evening in India. The zone is
    `user_settings.timezone`, the one store of it, which the Tasks and the
    Calendar clients write. This route only reads it.

    ``stored`` is ``false`` when the member has no saved zone, so a caller
    can say "UTC, because no zone is saved" and not claim that the member
    chose UTC. ``valid`` is ``false`` when the saved zone is not an IANA
    name, and the date is then the UTC date. It writes nothing, and it reads
    only the caller's own row: the address is the authenticated one, never a
    parameter (R11).

    ``day_start_hour`` (WS-66 RM-3) is the hour the member's day starts, by
    the one rule of :func:`member_day`, clamped as the shell's feed clamps it
    (``shell.state._hour``, 7 when none is saved). The reminder tools read it
    for "tomorrow morning". The zone keeps its own read above, so this field
    changes no zone answer.

    ``with_tasks=true`` (WS-MDC CC-2, `my_day_command_centre.md` §9.2) adds
    the Today set of the one predicate, ``today_rule.today_answer``: ``rows``
    (each task with its block and ``why``), ``total``, ``to_fit`` (the set
    minus the tasks with a block today), ``focus_cap`` and ``focus_count``.
    The set reads the same zone and the same date as ``today``. With no
    ``with_tasks`` the answer is the five keys above, and the read runs no
    extra statement, so the chat's clock read costs nothing more.

    With ``TODAY_RULE_ORGS`` on for the session's org, the answer adds
    ``today_rule: true``, as ``GET /projects/my/summary`` does. The chat reads
    it before the card of a focus mark (``writes._focus_day``). With the flag
    off, the key is absent.
    """
    # Imported here: `shell.state` reaches the projects routes through the feed.
    from gateway.routes.shell.state import DEFAULT_DAY_START, _hour

    email = actor(user).lower()
    at = today_rule.clock()
    extra: dict[str, Any] = {}
    async with _tenant_session() as db:
        stored = await stored_zone(db, email)
        _day_zone, hour = await member_day(db, user)
        if with_tasks:
            vis = await resolve_visibility(db, user)
            extra = await today_rule.today_answer(
                db, user, vis, today_rule.window_of(stored, at),
            )
    zone = zone_name(stored)
    return {
        "today": local_date(zone, at).isoformat(),
        "timezone": zone,
        "stored": stored is not None,
        "valid": stored is None or zone == str(stored),
        "day_start_hour": _hour(hour, DEFAULT_DAY_START, 23),
        **({"today_rule": True} if today_rule.today_rule_allowed(current_tenant()) else {}),
        **extra,
    }


def not_yet(
    defer_until: Any, start_date: Any, at: datetime, today: date | None = None,
) -> bool:
    """:data:`DEFERRED_CLAUSE`, negated, for a caller already holding the row.

    True while the task waits: my own ``defer_until`` is still ahead, or the
    shared ``start_date`` is after ``today`` — the member's date, from
    :func:`member_today`. Without one it falls back to ``at``'s UTC date.
    The SQL and this function are one rule in two forms, held together by
    ``tests/fixtures/deferred_parity.json`` — the unit test drives this, the
    live check drives the clause on Postgres, and `sharedFields.test.ts`
    drives the client's ``isTickled``.
    """
    defer = _as_utc(defer_until)
    if defer is not None and defer > at:
        return True
    if start_date is None:
        return False
    starts = start_date if not isinstance(start_date, datetime) else start_date.date()
    if isinstance(starts, str):
        starts = datetime.fromisoformat(starts[:10]).date()
    return starts > (today or at.date())


@router.get("/my/inbox")
async def my_inbox(
    user: UserContext = Depends(get_current_user),
    disposition: str | None = None,
    context: str | None = None,
    include_deferred: bool = False,
    include_done: bool = False,
    include_archived: bool = False,
    untriaged: bool = False,
    page: Page = Depends(),
) -> ListResponse:
    """My work — the org's tasks and my own, as one list, with my overlay.

    ``untriaged=true`` (WS-39 S6e, §4.8 point 2) narrows to the rows I have
    NEVER looked at: no ``pm_task_personal`` row of mine exists for them. It
    is the "From Projects" group at the top of My Tasks' inbox — a task a
    colleague assigned to me on a board, which the derivation rule of D53
    would otherwise file straight into Next Actions as if I had chosen it.
    A DISPOSITION write is the triage (``UNTRIAGED_CLAUSE`` says why a
    context or a planner block is not). Composed on the one membership
    fragment. Each row also carries ``assigned_by`` — who put it there.

    **No visibility clause**, deliberately, and for the same reason
    ``/assigned-to-me`` has none: assignment is itself the strongest claim to a
    task, so scoping this by project grants would hide work from the person
    asked to do it.

    Filtering by ``disposition`` matches the *effective* one — stated where the
    member has triaged, derived otherwise — so "show me my next actions" answers
    the same way whether or not they have been through the inbox. Filtering on
    the stored column alone would show an empty Next list to somebody with
    twenty assigned tasks.
    """
    if disposition is not None and disposition not in DISPOSITIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown disposition. One of: {list(DISPOSITIONS)}.",
        )

    email = actor(user).lower()
    clauses: list[str] = []
    extra: dict[str, Any] = {}
    if not include_deferred:
        # The tickler: a deferred task is not in the inbox until its date.
        # D77 — and not before the work's shared START date either. The two
        # clauses AND, so the task waits for the later of the two:
        # `defer_until` is mine, `start_date` is the team's.
        clauses.append(DEFERRED_CLAUSE)
        needs_today = True
    else:
        needs_today = False
    if context:
        clauses.append("lower(p.context) = :context")
        extra["context"] = context.strip().lower()
    if untriaged:
        clauses.append(UNTRIAGED_CLAUSE)

    sql = _MY_TASKS_SQL + ("".join(f" AND {c}" for c in clauses))
    items: list[dict[str, Any]] = []
    async with _tenant_session() as db:
        if needs_today:
            # F5 — the member's own date, never the database's UTC one. A
            # `date`, not a string: asyncpg types `CAST(:today AS date)` as a
            # date parameter and refuses text (measured on the live check).
            extra["today"] = await member_today(db, email)
        params = await my_tasks_binds(
            db, email, archived=include_archived, **extra,
        )
        # H-444 gap 4: a dispatched run sees only the rows of its own reach.
        run_vis = await run_visibility(db, user)
        reach, reach_binds = vis_reach(run_vis)
        rows = (await db.execute(
            text(sql + reach + _INBOX_ORDER), {**params, **reach_binds},
        )).fetchall()
        for row in rows:
            task, effective = _project_task(row)
            if not include_done and effective in ("DONE", "TRASH"):
                continue
            if disposition is not None and effective != disposition:
                continue
            items.append(task)
        # Task 6656. The member's request visibility, not the binds of the
        # lens: a holder of `data:org:read` sees the root, and the lens binds
        # say no.
        await mask_task_roots(db, run_vis or await resolve_visibility(db, user), items)
        # After the filters, not before: the board draws a face on every card,
        # so this is one extra query for the page rather than N for the rows —
        # and paying it for rows the filters just dropped is waste.
        await attach_assignees(db, items)
        await attach_my_parents(db, params, items, vis=run_vis)
        if untriaged:
            await _attach_assigned_by(db, email, items)
        await reveal_owned_origins(db, email, items)  # task 5134

    total = len(items)
    window = items[page.offset : page.offset + page.limit]
    return ListResponse(rows=window, total=total)


async def _attach_assigned_by(
    db: Any, email: str, items: list[dict[str, Any]],
) -> None:
    """Who assigned each row to ME — ``pm_task_assignees.assigned_by`` for my
    own assignee row. One query for the page. A row I hold by another arm
    (my personal project) has no such row and reads ``None``."""
    for row in items:
        row["assigned_by"] = None
    ids = [str(r["id"]) for r in items if r.get("id")]
    if not ids:
        return
    found = (await db.execute(
        text(
            "SELECT task_id, assigned_by FROM pm_task_assignees "
            " WHERE lower(assignee) = :who "
            "   AND task_id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"who": email, "ids": ids},
    )).fetchall()
    by_task = {str(r.task_id): getattr(r, "assigned_by", None) for r in found}
    for row in items:
        row["assigned_by"] = by_task.get(str(row["id"]))


#: The dispositions that say "not for now", so a due date does not make the
#: task a need. SOMEDAY is the member's deliberate "not now". REFERENCE is
#: information, not an action. WAITING is NOT here: an overdue waiting-for is
#: a cue to chase someone. ⚠️ **This tuple is the one owner of that rule.**
#: :data:`ACTIONABLE_CLAUSE` is built from it, :func:`my_due_tasks` filters
#: by it, and the shell's needs feed imports it as ``HIDDEN_DISPOSITIONS``.
NOT_NOW_DISPOSITIONS: tuple[str, ...] = ("SOMEDAY", "REFERENCE")

#: The effective dispositions that :func:`my_due_tasks` never returns.
NOT_DUE_WORK: frozenset[str] = frozenset({"DONE", "TRASH", *NOT_NOW_DISPOSITIONS})

#: "Still mine to act on": the lens rows whose EFFECTIVE disposition is not
#: in :data:`NOT_DUE_WORK`. It is :func:`effective_disposition`, in SQL, for
#: exactly those answers:
#:
#: * a closing lane is DONE (or TRASH when I stated TRASH), whatever I stated;
#: * a stated TRASH, SOMEDAY or REFERENCE stays so on an open lane;
#: * with nothing stated, a ``backlog`` lane derives SOMEDAY.
#:
#: A stated DONE on an open lane reads NEXT, so it stays in. ``my_due_tasks``
#: still runs the Python rule over every row it reads, so a drift between the
#: two can only narrow the answer, never widen it.
#: `test_shell_needs_r8.py::TestTheLensDueRead` holds the two to one answer on
#: a real database.
ACTIONABLE_CLAUSE = (
    "(s.category IS NULL OR s.category NOT IN (" + _CLOSED_LITERAL + "))"
    " AND p.disposition IS DISTINCT FROM 'TRASH'"
    + "".join(f" AND p.disposition IS DISTINCT FROM '{d}'" for d in NOT_NOW_DISPOSITIONS)
    + " AND NOT (p.disposition IS NULL AND s.category = 'backlog')"
)

#: Due before the start of the member's tomorrow, in the member's zone.
DUE_BY_TODAY_CLAUSE = (
    "t.due_at IS NOT NULL AND t.due_at < CAST(:due_before AS timestamptz)"
)

#: The order of the read: the oldest deadline first, then the id, so a tie
#: has one order and the LIMIT keeps the same rows on every load.
_DUE_ORDER = " ORDER BY t.due_at ASC, t.id LIMIT :limit"


async def my_due_rows(db: Any, email: str, *, limit: int,
                      at: datetime | None = None) -> dict[str, Any]:
    """My work that is due today or overdue, read on *db*, a session of the
    bound tenant: one bounded read of the lens, and the body of
    :func:`my_due_tasks`.

    The morning summary push reads here too (``reach/due_push.py``), so the
    push and My Day count the same rows. *email* is the member in lower case,
    from the session or from the loop's own member list, never from input.
    *at* is the time of the read. ``today`` and ``timezone`` are the values of
    ``GET /projects/my/today``.
    """
    size = max(1, int(limit))
    sql = (
        _MY_TASKS_SQL
        + f" AND {DEFERRED_CLAUSE} AND {DUE_BY_TODAY_CLAUSE} AND {ACTIONABLE_CLAUSE}"
        + _DUE_ORDER
    )
    items: list[dict[str, Any]] = []
    stored = await stored_zone(db, email)
    zone = zone_name(stored)
    today = local_date(zone, at or datetime.now(UTC))
    tomorrow = datetime.combine(
        today + timedelta(days=1), datetime.min.time(), tzinfo=ZoneInfo(zone),
    )
    params = await my_tasks_binds(
        db, email, archived=False, today=today, due_before=tomorrow,
        limit=size,
    )
    for row in (await db.execute(text(sql), params)).fetchall():
        task, effective = _project_task(row)
        if effective in NOT_DUE_WORK:
            continue
        items.append(task)
    return {"rows": drop_task_roots(items), "today": today.isoformat(), "timezone": zone}


async def my_due_tasks(user: UserContext, *, limit: int) -> dict[str, Any]:
    """My work that is due today or overdue: one bounded read of the lens.

    For the shell's needs feed (``navigation_shell.md`` §7.2). It is the
    inbox's own read, ``_MY_TASKS_SQL`` over the one membership fragment
    and :func:`my_tasks_binds`, with the inbox's default of no deferred
    task. It adds three narrowings: due before the member's tomorrow
    (:data:`DUE_BY_TODAY_CLAUSE`), still mine to act on
    (:data:`ACTIONABLE_CLAUSE`), and the oldest deadline first with a
    ``LIMIT``. So it is ONE query, whatever the size of the member's list.

    ⚠️ **Not ``my_inbox``.** ``my_inbox`` orders by the member's hand rank
    and pages in Python over every row, so a feed that paged it read the
    whole list up to three times, and still lost the oldest overdue task
    after 300 rows.

    Not a route. The shell calls it after its own ``feature:projects``
    check. It writes nothing, and the address is the authenticated one.
    The rows carry no assignees and no parent: the feed shows neither.
    ``today`` and ``timezone`` are the values of ``GET /projects/my/today``.
    """
    async with _tenant_session() as db:
        return await my_due_rows(db, actor(user).lower(), limit=limit)


#: Who closed the task: ``created_by`` of its newest ``status_change`` row
#: (``apply_status_transition`` writes it beside ``completed_at``). An
#: email, ``agent:<name>``, ``system:sync`` or ``system:workflow:<id>``.
#: ``seq`` breaks a tie of ``created_at`` (migration 213, H-159), in the order
#: of ``idx_pm_activities_task_seq``.
def _closed_by_sql(alias: str) -> str:
    """:data:`_CLOSED_BY_SQL` for the task of ``alias``. The blocker of
    :func:`my_unblocked_since` reads it on the alias ``b``."""
    return (
        "(SELECT a.created_by FROM pm_activities a"
        f" WHERE a.task_id = {alias}.id AND a.type = 'status_change'"
        " ORDER BY a.created_at DESC, a.seq DESC LIMIT 1)"
    )


_CLOSED_BY_SQL = _closed_by_sql("t")

#: The lens rows closed at or after ``:since``, the newest first. One row
#: for each task, so the shell's Handled group needs no dedup of its own.
_COMPLETED_SINCE_SQL = (
    "SELECT t.id, t.title, t.completed_at, " + _CLOSED_BY_SQL + " AS closed_by"
    + MY_TASKS_FROM
    + " AND t.completed_at IS NOT NULL"
    " AND t.completed_at >= CAST(:since AS timestamptz)"
    " ORDER BY t.completed_at DESC NULLS LAST, t.id LIMIT :limit"
)


async def my_completed_since(
    user: UserContext, since: datetime, *, limit: int,
) -> dict[str, Any]:
    """My tasks that closed at or after ``since``: one bounded read of the lens.

    For the shell's Handled group (``my_day_feed.md`` MD-2c). It reads the
    one membership fragment, ``MY_TASKS_FROM``, through
    :func:`my_tasks_binds`, so a task that is not in my lens never returns.
    ``closed_by`` is who moved the task into its closing lane.

    Not a route. The shell calls it after its own ``feature:projects``
    check. It writes nothing, and the address is the authenticated one.
    ``pm_tasks.completed_at`` has no index: the membership join bounds the
    read, and ``limit`` bounds the answer.
    """
    email = actor(user).lower()
    size = max(1, int(limit))
    async with _tenant_session() as db:
        params = await my_tasks_binds(
            db, email, archived=False, since=since, limit=size,
        )
        rows = (await db.execute(text(_COMPLETED_SINCE_SQL), params)).fetchall()
    return {"rows": [{
        "id": str(r.id),
        "title": r.title,
        "completed_at": _iso(r, "completed_at"),
        "closed_by": r.closed_by,
    } for r in rows]}


# ── The task kinds of My Day (WS-58 MD-3c, my_day_feed.md §5.9 item 11) ─────
#
# Three bounded reads of the lens for the feed's `tasks_followups` source.
# Each is `_MY_TASKS_SQL` over the one membership fragment and
# :func:`my_tasks_binds`, so each one binds the tenant and reads only the
# member's own lens. None is a route. The shell calls each after its own
# `feature:projects` check, and none writes.

#: The head of the select list of ``_MY_TASKS_SQL``. A feed read that needs
#: one more column puts it after this head (:func:`_with_columns`), so the
#: projection of a task stays the one projection.
_SELECT_HEAD = "SELECT t.*,"


def _with_columns(columns: str) -> str:
    """``_MY_TASKS_SQL`` with ``columns`` added to its select list. It raises
    when the head moved, so a change to the projection fails at import."""
    cut = _MY_TASKS_SQL.index(_SELECT_HEAD) + len(_SELECT_HEAD)
    return _MY_TASKS_SQL[:cut] + f"\n       {columns}," + _MY_TASKS_SQL[cut:]


#: The last change of a task, for me: the later of the shared row's and my
#: overlay's ``updated_at``. ``greatest`` skips a NULL, so a task with no
#: overlay row reads the shared row alone.
_LAST_CHANGE = "greatest(t.updated_at, p.updated_at)"

#: A waiting task that may be quiet: my overlay names when I delegated it.
#: The effective disposition is checked again in Python.
_QUIET_WAIT = (
    "(p.delegated_at IS NOT NULL"
    " AND p.delegated_at < CAST(:quiet_before AS timestamptz)"
    " AND (p.disposition = 'WAITING' OR p.disposition IS NULL))"
)
#: A next action that may be stale. A stated DONE on an open lane reads NEXT
#: (:func:`effective_disposition`), and so does an untriaged task of mine.
_QUIET_NEXT = (
    "(" + _LAST_CHANGE + " < CAST(:stale_before AS timestamptz)"
    " AND (p.disposition IN ('NEXT', 'DONE')"
    "      OR (p.disposition IS NULL AND EXISTS (SELECT 1 FROM pm_task_assignees a6"
    "          WHERE a6.task_id = t.id AND lower(a6.assignee) = :who))))"
)

#: The quiet read: the waiting rows first (their base is higher), then the
#: oldest, then the id, so the LIMIT keeps the same rows on every load.
_QUIET_SQL = (
    _with_columns(_LAST_CHANGE + " AS last_change_at")
    + f" AND {DEFERRED_CLAUSE} AND {ACTIONABLE_CLAUSE}"
    + f" AND ({_QUIET_WAIT} OR {_QUIET_NEXT})"
    + f" ORDER BY (CASE WHEN {_QUIET_WAIT} THEN 0 ELSE 1 END),"
    + f" coalesce(p.delegated_at, {_LAST_CHANGE}) ASC, t.id LIMIT :limit"
)

async def member_day(db: Any, user: UserContext) -> tuple[str, int | None]:
    """The member's zone and day start hour, by the one rule of the shell's
    state join (``shell.state._hours``), read on the caller's session.

    * A member with the Calendar pane (``feature:tasks``) reads
      ``tasks.settings._load``, the read of ``GET /tasks/settings``. It reads
      the row of the bound tenant. A stored 0 reads 7, and a member with no
      row gets the People schedule's seed (D-PC-16).
    * Any other member reads the zone alone (:func:`stored_zone`), and the
      hour is None: the caller takes the column default.

    WS-58 MD-3c fix round 1. It opens no session, so the feed's provider
    learns the day start inside the session it already holds.
    """
    if user.has_permission("feature:tasks"):
        from gateway.routes.tasks.core import _uid
        from gateway.routes.tasks.settings import _load

        settings = await _load(db, _uid(user))
        return zone_name(settings.timezone), settings.day_start_hour
    return zone_name(await stored_zone(db, user.email or "")), None


async def my_quiet_tasks(
    user: UserContext, *, limit: int, now: datetime | None = None,
) -> dict[str, Any]:
    """My waiting tasks that went quiet, and my next actions that went stale.

    For the feed's ``waiting_quiet`` and ``stale_next`` (``my_day_feed.md``
    §5.9 item 11). One bounded read of the lens: ``_MY_TASKS_SQL`` with the
    inbox's ``DEFERRED_CLAUSE``, ``ACTIONABLE_CLAUSE`` and the two time
    filters. Then the rule of :func:`effective_disposition` narrows the rows:

    * **waiting**: the effective disposition is ``WAITING``, and my
      ``delegated_at`` is MORE than ``item_lens.STALE_WAITING_DAYS`` days ago.
      The one rule of the app, so a nudge does not reset it. A task with no
      ``delegated_at`` never returns.
    * **stale**: the effective disposition is ``NEXT``, and the later of the
      task's and my overlay's ``updated_at`` is more than
      ``analytics.STALE_DAYS`` days ago.

    Each row carries its effective ``disposition`` and ``last_change_at``.
    The answer also gives the member's ``today``, ``timezone`` and
    ``day_start_hour`` by the rule of :func:`member_day` (None without the
    Calendar pane), so the feed's provider opens no second session to learn
    the member's day.
    """
    # Imported here: `item_lens` and `analytics` import this module.
    from gateway.routes.projects.analytics import STALE_DAYS
    from gateway.routes.projects.item_lens import STALE_WAITING_DAYS

    email = actor(user).lower()
    at = now or datetime.now(UTC)
    quiet_before = at - timedelta(days=STALE_WAITING_DAYS)
    stale_before = at - timedelta(days=STALE_DAYS)
    items: list[dict[str, Any]] = []
    async with _tenant_session() as db:
        zone, hour = await member_day(db, user)
        today = local_date(zone, at)
        params = await my_tasks_binds(
            db, email, archived=False, today=today, quiet_before=quiet_before,
            stale_before=stale_before, limit=max(1, int(limit)),
        )
        for row in (await db.execute(text(_QUIET_SQL), params)).fetchall():
            task, effective = _project_task(row)
            changed = getattr(row, "last_change_at", None)
            delegated = getattr(row, "p_delegated_at", None)
            if effective == "WAITING":
                if delegated is None or not delegated < quiet_before:
                    continue
            elif effective == "NEXT":
                if changed is None or not changed < stale_before:
                    continue
            else:
                continue
            task["last_change_at"] = changed.isoformat() if changed is not None else None
            items.append(task)
    return {"rows": drop_task_roots(items), "today": today.isoformat(), "timezone": zone,
            "day_start_hour": hour}


#: My task's blocker may be read by me: ``core.task_visibility_clause`` on
#: the alias ``b``, with my OWN grants, as ``_CHILD_VISIBLE`` does.
_BLOCKER_VISIBLE = task_visibility_clause(
    Visibility(unrestricted=False, email="", groups=()), "b",
)

#: The ``blocks`` links INTO my task, from a blocker in my organization.
_BLOCKERS_FROM = (
    " FROM pm_task_links l"
    " JOIN pm_tasks b ON b.id = l.source_task_id"
    " JOIN pm_task_statuses bs ON bs.id = b.status_id"
    " WHERE l.target_task_id = t.id AND l.link_type = 'blocks'"
    " AND b.organization_id = CAST(:vis_org AS uuid)"
)
#: A blocker that closed at or after ``:since``.
_CLOSED_SINCE = (
    f" AND bs.category IN ({_CLOSED_LITERAL})"
    " AND b.completed_at >= CAST(:since AS timestamptz)"
)

#: The newest blocker that closed since ``:since``. ⚠️ Its id, its title and
#: who closed it come back ONLY when I may read it. Else the row says only
#: that it is closed, and when, so no hidden title reaches the feed.
_UNBLOCKED_BY = (
    "(SELECT jsonb_build_object("
    f"'readable', ({_BLOCKER_VISIBLE}),"
    f" 'id', CASE WHEN ({_BLOCKER_VISIBLE}) THEN CAST(b.id AS text) END,"
    f" 'title', CASE WHEN ({_BLOCKER_VISIBLE}) THEN b.title END,"
    f" 'closed_by', CASE WHEN ({_BLOCKER_VISIBLE}) THEN {_closed_by_sql('b')} END,"
    " 'closed_at', b.completed_at)"
    + _BLOCKERS_FROM + _CLOSED_SINCE
    + " ORDER BY b.completed_at DESC NULLS LAST, b.id LIMIT 1) AS unblocked_by"
)

#: An open task of my lens that a blocker closed since ``:since``, and that
#: no blocker still blocks. "Still blocks" is ``relations.blocked_by_open``:
#: a blocker outside the closing categories. A blocker I cannot read counts
#: too, so a task stays blocked by work that I cannot see.
_UNBLOCKED_SQL = (
    _with_columns(_UNBLOCKED_BY)
    + f" AND {DEFERRED_CLAUSE} AND {ACTIONABLE_CLAUSE}"
    + " AND EXISTS (SELECT 1" + _BLOCKERS_FROM + _CLOSED_SINCE + ")"
    + " AND NOT EXISTS (SELECT 1" + _BLOCKERS_FROM
    + f" AND (bs.category IS NULL OR bs.category NOT IN ({_CLOSED_LITERAL})))"
    + " ORDER BY t.id LIMIT :limit"
)


async def my_unblocked_since(
    user: UserContext, since: datetime, *, limit: int, today: date | None = None,
) -> dict[str, Any]:
    """My open tasks whose last blocker closed at or after ``since``.

    For the feed's ``unblocked`` (``my_day_feed.md`` §5.9 item 11). One
    bounded read of the lens. It reads the incoming ``blocks`` links through
    ``idx_pm_task_links_target_task_id`` (``146_projects.sql``). Each row
    carries ``unblocked_by``: ``{readable, id, title, closed_by,
    closed_at}`` of the newest blocker that closed since ``since``. The id,
    the title and ``closed_by`` are None for a blocker that I cannot read.

    A deferred task stays out, as in the inbox (``DEFERRED_CLAUSE``).
    ``today`` is the member's own date. The feed passes it, and a caller that
    does not reads it from the member's zone (:func:`member_today`).
    """
    email = actor(user).lower()
    items: list[dict[str, Any]] = []
    async with _tenant_session() as db:
        params = await my_tasks_binds(
            db, email, archived=False, since=since, limit=max(1, int(limit)),
            today=today if today is not None else await member_today(db, email),
        )
        for row in (await db.execute(text(_UNBLOCKED_SQL), params)).fetchall():
            task, effective = _project_task(row)
            if effective in NOT_DUE_WORK:
                continue
            blocker = from_jsonb(getattr(row, "unblocked_by", None)) or {}
            readable = blocker.get("readable") is True
            task["unblocked_by"] = {
                "readable": readable,
                "id": str(blocker["id"]) if readable and blocker.get("id") else None,
                "title": blocker.get("title") if readable else None,
                "closed_by": blocker.get("closed_by") if readable else None,
                "closed_at": blocker.get("closed_at"),
            }
            items.append(task)
    return {"rows": drop_task_roots(items)}


#: The lens tasks due in a window, the soonest first. ``t.completed_at IS
#: NULL`` lets the read use ``idx_pm_tasks_due_at``, which holds only the
#: open rows.
_DUE_AHEAD_SQL = (
    _MY_TASKS_SQL
    + f" AND {ACTIONABLE_CLAUSE} AND t.completed_at IS NULL"
    " AND t.due_at >= CAST(:due_from AS timestamptz)"
    " AND t.due_at < CAST(:due_before AS timestamptz)"
    # ⚠️ Only the asked days, in SQL (MD-3c fix round 1). A work day between
    # two days away must not take a row of the LIMIT, or a task due on the
    # later day away is lost.
    " AND CAST(t.due_at AT TIME ZONE CAST(:due_zone AS text) AS date)"
    " = ANY(CAST(:due_days AS date[]))"
    + _DUE_ORDER
)


async def my_due_ahead(
    user: UserContext, start: datetime, end: datetime, *, limit: int,
    days: list[date], zone: str,
) -> dict[str, Any]:
    """My actionable tasks due at or after ``start`` and before ``end``,
    whose local due date in ``zone`` is one of ``days``.

    For the feed's ``absent_on_due`` (``my_day_feed.md`` §5.9 item 11). The
    feed calls it only when one of my absences falls in its window, and
    ``days`` are my days away. The window keeps the read on
    ``idx_pm_tasks_due_at``, and the days keep the LIMIT for the days that
    count. One bounded read of the lens, the soonest deadline first.
    """
    email = actor(user).lower()
    items: list[dict[str, Any]] = []
    async with _tenant_session() as db:
        params = await my_tasks_binds(
            db, email, archived=False, due_from=start, due_before=end,
            due_zone=zone_name(zone), due_days=sorted(set(days)),
            limit=max(1, int(limit)),
        )
        for row in (await db.execute(text(_DUE_AHEAD_SQL), params)).fetchall():
            task, effective = _project_task(row)
            if effective in NOT_DUE_WORK:
                continue
            items.append(task)
    return {"rows": drop_task_roots(items)}


# ── The projects I lead (WS-39 S6e, §4.8 point 1) ───────────────────────────
#
# `pm_projects.lead` is one address, indexed (`idx_pm_projects_lead`). A
# project I lead with no task assigned to me is invisible through the one
# membership fragment — nothing in it is MINE — yet it is the project I am
# answerable for. This route is the Projects view of My Tasks: the project,
# how much open work it holds, and the part of that work that is on my own
# plate, first.

#: Open work on one project, direct children only. The same question the
#: Areas count answers (`list_my_areas`), spelled through the closed
#: vocabulary rather than a category equality so `cancelled` closes too.
_OPEN_ON_PROJECT_SQL = """
SELECT count(*) FROM pm_tasks t
 WHERE t.project_id = CAST(:pid AS uuid)
   AND t.archived_at IS NULL
   AND NOT EXISTS (SELECT 1 FROM pm_task_statuses s
                    WHERE s.id = t.status_id
                      AND s.category IN ('done', 'cancelled'))
"""


def _led_project_to_dict(row: Any, open_tasks: int, off_lists: bool = False) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "task_prefix": getattr(row, "task_prefix", None),
        "open_tasks": int(open_tasks),
        # §9.8.5a: the project or one above it is done or stopped. Additive (R6).
        # Not "finished": the one above can be hidden, and then no text says it.
        "off_lists": off_lists,
        "my_tasks": [],
    }


@router.get("/my/led")
async def my_led_projects(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The projects where I am the lead, with their open work and mine.

    Tenant-bound on ``organization_id``, like every read here. The
    personal tree (``personal_owner IS NOT NULL``) is excluded: a member is
    never "lead" of their own inbox, and the column is NULL there anyway.
    Archived projects are excluded — leading a closed project is history.

    ``my_tasks`` is the member's OPEN tasks assigned to them in that project,
    read through ``_MY_TASKS_SQL`` so each carries the overlay and the same
    shape as ``/my/inbox`` — it is the same row, and the client's store
    holds one shape. ``open_tasks`` counts everybody's. A finished project
    counts 0 and says ``off_lists``: its open work is on no list (§9.8.5a).
    """
    email = actor(user).lower()
    async with _tenant_session() as db:
        # H-444 gap 4: a dispatched run sees only the projects and the rows
        # of its own reach.
        reader = await resolve_visibility(db, user)
        rows = await led_projects_for(
            db, email, vis=reader if getattr(user, "run_agent", None) else None,
            reader=reader,
        )
    return {"rows": rows, "total": len(rows)}


async def led_projects_for(
    db: Any, email: str, org: Any | None = None, *,
    vis: Visibility | None = None, reader: Visibility | None = None,
) -> list[dict[str, Any]]:
    """The route's body, on a session — so the live check (R8) can ask the
    question from another tenant's side by overriding ``org``, the way
    ``live_ws39_s6a.py`` overrides ``vis_org``.

    *vis* is ``core.run_visibility`` of the caller (H-444 gap 4). For a
    dispatched run, each project and each task row must be in the run's
    reach. ``None`` changes nothing.

    *reader* is ``core.resolve_visibility`` of the caller. It masks a hidden
    root of a task (task 6656). Without it, no task carries its root."""
    who = (email or "").strip().lower()
    org = org if org is not None else await resolve_organization_id(db, who)
    # A member the directory does not know has no tenant. Bound through as
    # NULL, the way `my_tasks_binds` binds it: `= CAST(NULL AS uuid)` matches
    # nothing and the answer is an empty list, not a 500 on `CAST('None')`.
    org_bind = str(org) if org is not None else None
    reach_project, reach_task, reach_binds = "", "", {}
    if vis is not None:
        reach_project = f"   AND {vis.project_clause('id')} "
        reach_task = f" AND {task_visibility_clause(vis)}"
        reach_binds = {**vis.params, "vis_org": org_bind}
    rows = (await db.execute(
        text(
            "SELECT * FROM pm_projects "
            " WHERE organization_id = CAST(:vis_org AS uuid) "
            "   AND lower(lead) = :who "
            "   AND personal_owner IS NULL "
            "   AND archived_at IS NULL "
            + reach_project +
            " ORDER BY lower(name)"
        ),
        {**reach_binds, "vis_org": org_bind, "who": who},
    )).fetchall()
    if not rows:
        return []
    closed = {
        str(r.id) for r in
        (await db.execute(text(_FINISHED_SQL), {"vis_org": org_bind})).fetchall()
    }
    led: dict[str, dict[str, Any]] = {}
    for row in rows:
        if str(row.id) in closed:
            led[str(row.id)] = _led_project_to_dict(row, 0, off_lists=True)
            continue
        count = (await db.execute(
            text(_OPEN_ON_PROJECT_SQL), {"pid": str(row.id)},
        )).scalar() or 0
        led[str(row.id)] = _led_project_to_dict(row, count)

    # My own open work on those projects, in the inbox's shape. One query
    # over the one fragment, narrowed to the led ids so Postgres does the
    # narrowing rather than the loop below.
    sql = (_MY_TASKS_SQL + " AND t.project_id = ANY(CAST(:led_ids AS uuid[]))"
           + reach_task)
    mine: list[dict[str, Any]] = []
    params = {
        **await my_tasks_binds(db, who, archived=False, led_ids=list(led)),
        **reach_binds,
        "vis_org": org_bind,
    }
    for lens_row in (await db.execute(text(sql), params)).fetchall():
        task, effective = _project_task(lens_row)
        if effective in ("DONE", "TRASH") or not task["is_mine"]:
            continue
        mine.append(task)
    if reader is None:
        drop_task_roots(mine)
    else:
        await mask_task_roots(db, reader, mine)
    await attach_assignees(db, mine)
    await attach_my_parents(db, params, mine, vis=vis)
    await reveal_owned_origins(db, who, mine)  # task 5134
    for task in mine:
        led[str(task["project_id"])]["my_tasks"].append(task)
    return list(led.values())


async def in_my_tree(db: Any, email: str, task: Any) -> bool:
    """Whether ``task`` lives in MY personal tree: my root or one of my Areas.

    Both carry ``personal_owner`` (an Area inherits it), so the project's own
    column answers without a walk. A team project has none.
    """
    # The privacy guard's own read (`core.assert_move_keeps_privacy`), with
    # both ends the task's project.
    rows = (await db.execute(
        text(
            "SELECT id, personal_owner FROM pm_projects "
            "WHERE id IN (CAST(:old AS uuid), CAST(:new AS uuid))"
        ),
        {"old": str(task.project_id), "new": str(task.project_id)},
    )).fetchall()
    owner = next((r.personal_owner for r in rows if str(r.id) == str(task.project_id)), None)
    return bool(owner) and str(owner).strip().lower() == email


@router.delete("/my/tasks/{task_id}")
@transient_as_409
async def purge_my_task(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    """Delete a task for good — ONLY one in my personal tree (WS-39 S6g).

    My Tasks' delete is a soft TRASH on my overlay, and the purge that
    finalises it used to be ``DELETE /projects/tasks/{id}``. That route admits
    anybody who can see the task, so a member who deleted a task a colleague
    had assigned from a board removed it for the whole team once the Undo
    window closed. The rule: **My Tasks never hard-deletes a task that is not
    in my personal tree.** A board task leaves my lists through the overlay
    (TRASH) and stays on the board.

    The client refuses the purge before any request (``canPurge``). This route
    is the second fence: it answers 409 for a task outside my tree, and the
    check and the delete share one transaction.
    """
    email = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        if not await in_my_tree(db, email, task):
            raise HTTPException(
                status_code=409,
                detail="This task is on a team board. My Tasks can only remove "
                       "it from your lists, never delete it for the team.",
            )
        # S6g repair (P2-a). A task in my tree that somebody else is also on
        # is theirs too. The assign guard should keep a colleague out of my
        # tree, but a row from before that guard, or a gap in it, must not
        # let my purge delete their work.
        others = [
            r.assignee for r in (await db.execute(
                text(
                    "SELECT assignee FROM pm_task_assignees "
                    "WHERE task_id = CAST(:tid AS uuid)"
                ),
                {"tid": task_id},
            )).fetchall()
            if (r.assignee or "").strip().lower() != email
        ]
        if others:
            raise HTTPException(
                status_code=409,
                detail="Somebody else is assigned to this task. My Tasks can "
                       "only remove it from your lists.",
            )
        result = await delete_task_in(db, task)
    await emit("pm.task.deleted", {"task_id": task_id})
    return result


@router.get("/my/tasks/{task_id}")
async def my_task(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """One task, in exactly the shape ``/my/inbox`` gives it.

    Spec: ``task_manager_app.md`` §13.5 · **D53** · ticket WS-39 S3a-client.

    **Why this exists.** A `MyTask` edit is not one write any more. Changing a
    title touches ``pm_tasks``; changing a disposition touches
    ``pm_task_personal``; both at once is two requests to two routes that each
    answer with their own half. The client needs the WHOLE task back — that is
    what its store holds — and the three ways of getting it are: have the client
    stitch two partial responses together, widen one of the write routes to
    return the merge, or read the task back through the projection that already
    defines what a task looks like to this member. Only the third leaves one
    definition of the shape.

    ``GET /projects/tasks/{id}`` is NOT that route and must not be mistaken for
    it: it answers with the task as the PROJECT sees it — no overlay, so no
    disposition, no context, no block. A member reading their own task through
    it would find their triage missing and, worse, would find it MISSING rather
    than refused.

    404 when the task exists but is not mine, which is the same answer as when
    it does not exist — deliberately. ``_MY_TASKS_SQL`` decides membership, and
    it is the same clause the list uses, so a task cannot be readable singly and
    invisible in the list.
    """
    email = actor(user).lower()
    async with _tenant_session() as db:
        # H-444 gap 4: a dispatched run reads only a task of its own reach.
        reader = await resolve_visibility(db, user)
        return await _read_my_task(
            db, email, task_id, reader=reader,
            run_vis=reader if getattr(user, "run_agent", None) else None,
        )


#: The lanes of one status set, in board order. A constant, so the live test
#: (`test_projects_done_guard.py`) runs the route's own statement (R8).
MY_TASK_LANES_SQL = (
    "SELECT id, name, category, position, color, is_default "
    "  FROM pm_task_statuses WHERE project_id = CAST(:root AS uuid) "
    " ORDER BY " + status_order_sql()
)


@router.get("/my/tasks/{task_id}/lanes")
async def my_task_lanes(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The lanes one of MY tasks can be in — id, name, category, position
    and colour — behind the same membership check as the single read (WS-39
    S6e repair). The colour lets the status menu draw each lane in the hue
    its board draws it (D79).

    The shared task body draws a Status select. ``/nodes/{id}/statuses`` is
    behind the project grant, and a member who reaches a task by assignment
    alone holds none, so that read 404s and the select is dead. Here the
    membership fragment is the grant: ``_read_my_task`` answers 404 for a
    task that is not mine, exactly as ``/my/tasks/{id}`` does.

    The chat uses this route too (Task 3865). ``update_task`` resolves a
    status NAME through it when the project read 404s, and ``vocabulary``
    does the same when it gets a ``task_id``. It answers lanes only: no
    counts, no tags and no name of a project, so it shows an assignee no more
    than the task shows. Fence: tests/unit/test_projects_status_read_assignee_r8.py.

    A sibling read rather than a field on ``/my/tasks/{id}``, on purpose.
    ``test_the_inbox_and_the_calendar_project_the_same_task_shape`` holds the
    three personal readers to one key set, so the client's one mapper never
    reads ``undefined`` off the short one — and a lane list on every inbox
    row would be a query per root on every page. ``status_owner_id`` walks to
    the node that owns the set (migration 196), the board's own resolution.
    """
    email = actor(user).lower()
    async with _tenant_session() as db:
        task = await _read_my_task(
            db, email, task_id, run_vis=await run_visibility(db, user),
        )
        owner = await status_owner_id(db, str(task["project_id"]))
        rows = (await db.execute(
            text(MY_TASK_LANES_SQL), {"root": owner},
        )).fetchall()
    lanes = [
        {
            "id": str(r.id), "name": r.name, "category": r.category,
            "position": r.position, "color": getattr(r, "color", None),
            "is_default": bool(getattr(r, "is_default", False)),
        }
        for r in rows
    ]
    return {"rows": lanes, "total": len(lanes)}


async def _read_my_task(
    db: Any, email: str, task_id: str, run_vis: Visibility | None = None,
    *, reader: Visibility | None = None,
) -> dict[str, Any]:
    """One task in ``/my/inbox``'s shape, or 404 — the read every personal
    write answers with (WS-39 S6a: batch and organize read back through here,
    for the reason ``my_task``'s docstring gives).

    *reader* is ``core.resolve_visibility`` of the caller, for the mask of a
    hidden root (task 6656). Without it, the task carries no root.

    *run_vis* is ``core.run_visibility`` of the caller (H-444 gap 4). For a
    dispatched run it holds the task, and its parent's title, to the run's
    reach. For anyone else it is ``None``."""
    reach = vis_reach(run_vis)
    sql = _MY_TASKS_SQL + " AND t.id = CAST(:tid AS uuid)" + reach[0]
    # Reachable when archived: the client reads a task back after archiving
    # it, and a 404 there would look like the task was destroyed rather than
    # filed.
    binds = await my_tasks_binds(db, email, archived=True, tid=task_id)
    row = (await db.execute(text(sql), {**binds, **reach[1]})).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No such task")
    task, _ = _project_task(row)
    if reader is None:
        drop_task_roots([task])
    else:
        await mask_task_roots(db, reader, [task])
    await attach_assignees(db, [task])
    await attach_my_parents(db, binds, [task], vis=run_vis)
    await reveal_owned_origins(db, email, [task])  # task 5134
    return task


def calendar_key(task: dict[str, Any]) -> tuple[str, str]:
    """The order of ``/my/calendar``: the start, then the task id.

    The chat pages this list (``my_tasks_list_schedule``), so two blocks at
    one start must keep one order, or page 2 can repeat a block.
    """
    return (str(task.get("scheduled_start") or ""), str(task.get("id") or ""))


class CalendarRead(ListResponse):
    """The body of ``/my/calendar``: the task rows, and the calendar entries.

    WS-CAL CE-4 (``calendar_events_reminders.md`` §3.4). ``entries`` is set
    only when the entry query ran: ``CALENDAR_EVENTS`` on and the caller
    holds ``feature:tasks``. The route answers with
    ``response_model_exclude_unset``, so in every other case the body is the
    body of today, ``rows`` and ``total`` alone. A subclass and not a plain
    dict, because ``routes/shell/feed.py`` reads ``.rows`` off the answer,
    and a dict would give it no rows with no error.
    """

    entries: list[dict] | None = None


def _may_read_entries(user: Any) -> bool:
    """The Calendar pane's gate (D138 Q10, ``feature:tasks``). It fails closed
    for anything that is not a resolved ``UserContext``."""
    check = getattr(user, "has_permission", None)
    return bool(check and check("feature:tasks"))


def _http_read_wants_entries() -> bool:
    """An HTTP read of ``/my/calendar`` asks for the entries (§3.4).

    A dependency and not a query parameter, so no request can turn it off.
    Only an in-process caller passes ``with_entries=False``: the My Day feed
    (``routes/shell/feed.py``), which reads blocks and never entries, because
    no lens other than the Calendar reads ``calendar_entries`` (repair round
    1)."""
    return True


@router.get(
    "/my/calendar", response_model=CalendarRead, response_model_exclude_unset=True,
)
async def my_calendar(
    start: str,
    end: str,
    include_done: bool = False,
    user: UserContext = Depends(get_current_user),
    with_entries: bool = Depends(_http_read_wants_entries),
) -> CalendarRead:
    """My scheduled blocks in a window — the Calendar app's one read.

    Spec: ``calendar_focus_os.md`` §10 · **D54** · ticket WS-39 S3a.

    **Why this exists rather than filtering ``/my/inbox`` client-side.** The
    inbox answers "what is on my plate", which is unbounded; a calendar week
    asks for a handful of rows out of it. Pushing the window into SQL is what
    lets migration 187's partial index do the work — verified as an
    ``Index Scan``, not merely present (``tests/live/live_ws39_s3a.sql`` CHECK
    7). The old calendar read the whole item list into the browser and filtered
    there, which is affordable at a hundred tasks and not at ten thousand.

    **The window is half-open, ``[start, end)``**, so consecutive weeks tile
    without overlapping and a block starting exactly at midnight belongs to one
    day rather than two.

    **Scoped to the caller, and only ever to the caller.** The identity comes
    from the session; there is deliberately no ``?member=``. Somebody else's
    calendar is a different question with a different answer (whose blocks are
    legible to whom is out of scope by D54.4), and the way that question gets
    answered accidentally is a parameter like this one.

    ⚠️ Returns tasks with **my block attached**, not bare blocks: the calendar
    draws a task, and a payload of blocks would send it back for every title.

    **DONE and TRASH are excluded unless ``include_done``** — the same rule, the
    same parameter name and the same effective-disposition derivation
    ``/my/inbox`` applies, because they are two lenses on one list and a task
    the member trashed must not keep occupying an hour of their week. The
    disposition is EFFECTIVE (stated where triaged, derived otherwise), so a
    task closed on the team's board leaves the calendar without anyone having
    triaged it personally.

    **Calendar entries (WS-CAL CE-4, §3.4).** With ``CALENDAR_EVENTS`` on and
    ``feature:tasks``, one more query runs in the same session: the events in
    the window that I own or attend (``tasks/entries.read_my_entries``). They
    go under ``entries``, never into ``rows``, because the client maps each
    row to a task and the chat pages ``rows`` by :func:`calendar_key`. The
    flag off runs no entry query, and the body has no ``entries`` key.
    """
    # ⚠️ Parsed explicitly, NOT through `coerce_write_values`. That helper keys
    # off an allow-list of COLUMN names, and these two are bind parameters — so
    # it would pass them through as strings and bind text to a timestamptz
    # comparison. The same trap as the columns themselves; different reason, so
    # naming it here rather than widening the column list with two non-columns.
    #
    # ⚠️ Both ends go through `_as_utc`, for the reason written there: a caller
    # may send one bound with an offset and the other without (a
    # `datetime-local` picker on one end of the week and an ISO instant on the
    # other), and comparing those two raises `TypeError` → 500 on the line
    # below. It also stops a naive bound being resolved by the CONNECTION's
    # TimeZone in the SQL comparison, which would silently shift the week.
    try:
        window = {
            "start": _as_utc(datetime.fromisoformat(start)),
            "end": _as_utc(datetime.fromisoformat(end)),
        }
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=422,
            detail="start and end must be ISO-8601 instants.",
        ) from exc
    if window["end"] <= window["start"]:
        raise HTTPException(status_code=422, detail="end must be after start.")

    email = actor(user).lower()
    sql = _MY_TASKS_SQL + (
        " AND p.scheduled_start >= :start AND p.scheduled_start < :end"
    )
    items: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] | None = None
    async with _tenant_session() as db:
        # A week never shows archived work. There is no `include_archived`
        # here on purpose: "show me the archive" is a list question, and a
        # calendar that could answer it would draw archived tasks over live
        # ones in the same hour.
        params = await my_tasks_binds(db, email, archived=False, **window)
        # H-444 gap 4: a dispatched run sees only the rows of its own reach.
        run_vis = await run_visibility(db, user)
        reach, reach_binds = vis_reach(run_vis)
        rows = (await db.execute(
            text(sql + reach), {**params, **reach_binds},
        )).fetchall()
        for row in rows:
            task, effective = _project_task(row)
            if not include_done and effective in ("DONE", "TRASH"):
                continue
            items.append(task)
        # Task 6656. A hidden root goes out as null, with its flag.
        await mask_task_roots(db, run_vis or await resolve_visibility(db, user), items)
        await attach_assignees(db, items)
        await attach_my_parents(db, params, items, vis=run_vis)
        await reveal_owned_origins(db, email, items)  # task 5134
        # CE-4: the entries, in the same session. The flag is read first, so
        # with it off nothing else here runs.
        # H-444 gap 4: a dispatched run reads no calendar entry. The entries
        # are the member's own, and no entry is in the reach of a task.
        if (with_entries and events_enabled() and _may_read_entries(user)
                and not getattr(user, "run_agent", None)):
            org = str(user.organization_id or "") or None
            entries = await read_my_entries(
                db, email, window["start"], window["end"],
                invites=invites_allowed(org), rsvp=rsvp_allowed(org, email),
                mail_rsvp=mail_rsvp_allowed(org, email))

    items.sort(key=calendar_key)
    # Deliberately unpaged: a window is already the bound, and a paged calendar
    # week would be a page of Tuesday.
    if entries is None:
        return CalendarRead(rows=items, total=len(items))
    return CalendarRead(rows=items, total=len(items), entries=entries)


@router.get("/my/contexts")
async def my_contexts(user: UserContext = Depends(get_current_user)) -> dict:
    """The contexts this member actually uses, with counts.

    Derived from their own rows rather than from a configured list: a context
    vocabulary somebody has to maintain is a context vocabulary that goes stale,
    and GTD contexts are personal by nature.
    """
    email = actor(user).lower()
    async with _tenant_session() as db:
        # H-444 gap 4: a dispatched run counts only the rows of its reach.
        rows = await member_contexts(db, email, reach=await run_reach(db, user))
        return {
            "rows": [
                {"context": r.context, "total": int(r.total)} for r in rows
            ],
            "total": len(rows),
        }


async def member_contexts(
    db: Any, email: str, reach: tuple[str, dict[str, Any]] = ("", {}),
) -> list[Any]:
    """The contexts one member uses, from their overlay rows, with counts.

    Shared by `GET /projects/my/contexts` and the AI seam's pm arm
    (`routes/projects/item_lens.py`). One query, so the prompts and the
    picker agree about which contexts exist.

    *reach* is ``core.run_reach`` of the caller (H-444 gap 4). It is empty
    for anyone but a dispatched run.
    """
    return (await db.execute(
        text(
            "SELECT p.context AS context, count(*) AS total "
            "FROM pm_task_personal p "
            "JOIN pm_tasks t ON t.id = p.task_id "
            "WHERE lower(p.member_email) = :who AND p.context IS NOT NULL "
            "  AND t.archived_at IS NULL "
            # Work of a finished project is on no list, so it is no evidence of
            # a context in use (§9.8.5a). This read binds no ``:vis_org``.
            f" AND {on_lists_clause('t', org=SESSION_ORG)} "
            + (f"{reach[0]} " if reach[0] else "")
            + "GROUP BY p.context ORDER BY count(*) DESC, p.context"
        ),
        {**reach[1], "who": email},
    )).fetchall()


# ── Completion, from the personal side ──────────────────────────────────────

#: MCP task 1095. ``meta.kind`` of the timeline line that the tick writes when
#: it marks the linked email thread Done.
EMAIL_THREAD_DONE_KIND = "email_thread_done"


async def _record_thread_done(db: Any, task: Any, email: str) -> None:
    """One ``system`` line on the task: the tick marked its email thread Done.

    The body names the change and the client (``ACTOR_VIA``). ``meta`` holds
    ``kind``, and ``record_activity`` adds ``via``. ⚠️ No mailbox id goes in:
    ``GET /projects/tasks/{id}/timeline`` returns ``meta`` to every member who
    sees the task, and only the mailbox owner may read the ids (D-EM-4). No
    subject and no text of the mail goes in either.

    A failed line must not roll the tick back. The write runs in a savepoint,
    and an error is logged and dropped. The one timeline writer is ``record_activity``."""
    via = ACTOR_VIA.get("")
    body = "Marked the linked email thread Done" + (f" (client {via})" if via else "")
    try:
        async with _savepoint(db):
            await record_activity(
                db, activity_type="system", created_by=email, task_id=str(task.id),
                body=body, meta={"kind": EMAIL_THREAD_DONE_KIND})
    except Exception:  # the line is a record, never a gate
        _log.warning("projects.email_thread_line_failed", task_id=str(task.id),
                     exc_info=True)


@contextlib.asynccontextmanager
async def _savepoint(db: Any) -> AsyncIterator[None]:
    """A ``SAVEPOINT`` around one write, so its error leaves the transaction
    usable. A test fake with no nested transaction passes through (the idiom
    of ``agent_runs._savepoint``)."""
    begin_nested = getattr(db, "begin_nested", None)
    if begin_nested is None:
        yield
        return
    async with begin_nested():
        yield


async def complete_for_member(
    db: Any, task: Any, email: str,
) -> tuple[dict[str, Any], ThreadMarkedDone | None]:
    """Move a task into its done lane, and mark it DONE on MY overlay.

    Returns the move and the email thread that it marked Done, or None for no
    thread. ⚠️ The caller hands the second value to
    ``email_link.queue_label_step`` AFTER its transaction commits (task 6520).
    That step puts the label "Done" on the thread, here and at the provider.
    Fence: ``test_task_linked_email.py``
    ``test_each_caller_hands_on_the_marked_thread``.

    The one completion path. `POST /projects/tasks/{id}/complete` calls it,
    and so does the AI seam when an email thread closes
    (`routes/projects/item_lens.py`). Two effects, one helper, because a
    caller that moved the status and forgot the overlay would leave a
    finished task in the member's Next list, and the reverse would mark a
    team task finished in one list while the board still shows it open.

    Three more effects ride on it, so no caller can forget one: the
    `pm.task.status_changed` event the workflow engine binds triggers to
    (`routes/workflows/catalog.py`), and, for a task captured from an email,
    the thread is marked Done through `propagate_task_done_to_thread`. This
    function is the only caller of that hop. Three paths reach it: the tick
    (`POST /projects/tasks/{id}/complete`), organize do-now
    (`organize_my_task`, kind `do-now`), and `item_lens._PmLens.mark_done_by_thread`
    when a thread is already Done. The hop writes the status row only, and it
    runs in a savepoint. So the close stands when that write fails. When the
    hop marks the thread Done, the task timeline gets one `system` line
    (`_record_thread_done`, MCP task 1095). ⚠️ `PATCH /projects/tasks/{id}`
    does not call the hop, so a status move leaves the thread alone (owner
    choice A, 2026-11-11). Fence:
    `test_task_linked_email.py` `test_only_the_tick_modules_reach_the_done_hop`.

    `task` is any row carrying `id`, `project_id`, `status_id` and, when it
    has one, `origin`.
    """
    from gateway.routes.projects.core import apply_status_transition

    # The FIRST Done status by position (D79). There is no "chosen" Done
    # status: `is_default` was retired on 2026-09-06, and the order the owner
    # drags in the status editor is the whole control. Mark done never asks,
    # so a set with "Shipped" above "Done" completes into "Shipped", and the
    # client's receipt names it. `load_default_status` is the one place that
    # question is answered. Every set keeps a Done status (D79), so its 422
    # can only fire on a set that predates the guard.
    done = await load_default_status(
        db, await status_owner_id(db, str(task.project_id)), "done",
    )
    moved = await apply_status_transition(
        db, task, str(done.id), created_by=email,
    )
    # And the member's own view of it follows, so a completed task does not
    # sit in their Next list contradicting the board.
    await _upsert_personal(db, str(task.id), email, {"disposition": "DONE"})
    marked: ThreadMarkedDone | None = None
    if getattr(task, "origin", None):
        # projects -> tasks is the allowed import direction. Function-local so
        # the leaf this package imports at load gains no edge.
        from gateway.routes.tasks import email_link

        # The savepoint: an SQL error that is only suppressed leaves the
        # transaction aborted, and the tick is then lost.
        try:
            async with _savepoint(db):
                marked = await email_link.propagate_task_done_to_thread(
                    db, task, closer_email=email)
        except Exception as exc:  # best effort: the tick stands
            marked = None
            _log.warning("projects.email_thread_done_failed",
                         task_id=str(task.id), error_type=type(exc).__name__)
        if marked is not None:
            await _record_thread_done(db, task, email)
    await emit("pm.task.status_changed", {
        "task_id": str(task.id), "from": moved["from"].name,
        "to": moved["to"].name, "to_category": moved["to"].category,
    })
    return moved, marked


@router.post("/tasks/{task_id}/complete")
async def complete_task(
    task_id: str, background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
    include_subtasks: bool = False,
) -> dict:
    """Tick a task off from my inbox.

    This moves the task's SHARED status into its project's done lane — it is not
    a personal-only "done". That is the cohesion the one-store design buys:
    finishing something in your own list finishes it for the project, at the
    same instant, because there is one row. A personal-only completion would be
    a member quietly marking a team task finished while the board still shows it
    open, which is the exact drift a mirror produces.

    D-PM-38 decision 2 (S5). ``?include_subtasks=true`` completes every open
    descendant too, each into the first Done status of its OWN set
    (``cascade.complete_subtree``), in this transaction. The default is
    false: the owner's prompt defaults to "Only this task", and old callers
    keep completing one task. The Projects chat's `complete` sends it for a
    member's "yes", which it asks for first (WS-46 P6). The reply then carries
    ``subtasks_completed`` and ``subtask_changes`` (each child's status before
    and after), which is what the client's Undo puts back.

    Task 6520: a task from an email marks its thread Done in this transaction.
    The labels of the thread follow after the commit and after the answer
    (``email_link.queue_label_step``), so the tick makes no provider call. With
    ``EMAIL_MARK_DONE_ORGS`` off, a rules job can still hold the status row
    during its own calls, and the tick then waits for that job (§10.4.6).
    """
    from gateway.routes.tasks.email_link import queue_label_step

    email = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, task)
        # The subtree FIRST. `complete_for_member` emits the parent's
        # `pm.task.status_changed` inside this transaction, so a cascade that
        # refuses after it would have announced a completion that rolled back
        # (review of #493). The cascade's own events wait for the commit.
        cascade = (
            await complete_subtree(db, vis, task_id, by=email)
            if include_subtasks else None
        )
        moved, marked = await complete_for_member(db, task, email)
        result = await task_row(db, vis, moved["row"])
        # WS-55 EA-12c — the agent pill survives a completion (EA12-10).
        await attach_agent_state(db, [result])
        if cascade is not None:
            result["subtasks_completed"] = len(cascade.ids)
            result["subtask_changes"] = cascade.changes
    queue_label_step(background, marked)
    if cascade is not None:
        await emit_all(cascade.events)
    return result


# ── Organize: one clarify decision, atomically ──────────────────────────────

def _validate_decision(payload: OrganizeIn) -> str:
    """The decision's own rules, or a 400 — the same messages
    ``routes/tasks/items.py::organize_item`` answers, so the Clarify card's
    error handling did not have to learn a second vocabulary at the cutover.
    Returns the disposition the kind states."""
    disposition = ORGANIZE_KINDS.get(payload.kind)
    if disposition is None:
        raise HTTPException(status_code=400, detail=f"Unknown kind: {payload.kind}")
    if payload.kind in _ACTIONABLE_KINDS and not (payload.next_action or "").strip():
        raise HTTPException(status_code=400, detail="next_action is required")
    if payload.kind == "delegate" and not payload.assignee:
        raise HTTPException(status_code=400, detail="assignee is required")
    if payload.kind == "project" and not (payload.outcome or "").strip():
        raise HTTPException(status_code=400, detail="outcome is required")
    if payload.kind == "calendar" and not (payload.due_at or "").strip():
        # GTD hard landscape: a calendar decision WITHOUT a date silently
        # produced a hard-date item with no date — invisible on the Calendar
        # view. Refuse with the reason instead.
        raise HTTPException(status_code=400,
                            detail="due_at is required for a calendar decision")
    validate_overlay({"energy": payload.energy})
    return disposition


def _is_delegated(payload: OrganizeIn) -> bool:
    """Sort→Shape: OWNER is an axis independent of SIZE and WHEN. The legacy
    ``kind="delegate"`` always delegates; any other actionable kind ALSO
    delegates when it carries an assignee — so a task can be a project,
    delegated, with a deadline, all at once."""
    return payload.kind == "delegate" or (
        payload.kind in ("next", "project", "calendar")
        and payload.assignee is not None
    )


async def step_status(db: Any, parent: Any) -> Any:
    """The status a new step of ``parent`` lands in (D-PM-38, Subtasks S4).

    A step is in the parent's project, so its status set is the one that
    owns the parent's project. The rule itself is ``core.parent_lane_status``,
    the ONE seam every creator of a step shares: the parent's lane when it is
    open and not triage, else ``load_default_status`` (D79).

    Before S4 every step took the first lane. In a personal project that lane
    is Inbox, category ``backlog``, so ``derive_disposition`` read the step as
    SOMEDAY and it left the member's Next Actions the moment it was made.
    """
    return await parent_lane_status(
        db, parent, await status_owner_id(db, str(parent.project_id)))


async def step_overlay(db: Any, email: str, parent: Any) -> dict[str, Any] | None:
    """What a new step states on MY list: NEXT when I stated NEXT on the parent.

    D-PM-38 (Subtasks S4). A step is a piece of the parent's work. When the
    member said the parent is a next action, a step of it is one too. Any
    other stated value, or none, states nothing, and the step derives its
    disposition off its lane, as every untriaged task does.
    """
    row = (await db.execute(
        text(
            "SELECT disposition FROM pm_task_personal "
            "WHERE task_id = CAST(:tid AS uuid) AND lower(member_email) = :who"
        ),
        {"tid": str(parent.id), "who": email.lower()},
    )).fetchone()
    if row is not None and getattr(row, "disposition", None) == "NEXT":
        return {"disposition": "NEXT"}
    return None


def step_texts(created: list[str], titles: list[str]) -> list[tuple[str, list[Saved]]]:
    """The new steps as ``link_from_text`` takes them (WS-57 TR-5).

    ``_add_subtasks`` skips a blank title and keeps the order, so its ids pair
    with the titles that are not blank. A new step has no old title.
    """
    named = [t.strip() for t in titles if (t or "").strip()]
    return [(tid, [(t, False, None)]) for tid, t in zip(created, named, strict=False)]


async def _add_subtasks(
    db: Any, email: str, parent: Any, titles: list[str], *, source: str | None,
) -> list[str]:
    """Child ``pm_tasks`` under ``parent``: same project, self-assigned, in the
    order given. Blank titles are skipped. Returns the new ids.

    *source* is the ``pm_tasks.source`` of each step. Each door passes
    :func:`acting_task_source` of its user (task 6270).

    Each step lands in the parent's lane when that lane is open
    (:func:`step_status`) and states NEXT when the parent does
    (:func:`step_overlay`). Both doors that add a step from My Tasks come
    here: organize, and ``POST /my/tasks/{id}/subtasks``.
    """
    project_id = str(parent.project_id)
    root = str(parent.root_project_id)
    status = await step_status(db, parent)
    overlay = await step_overlay(db, email, parent)
    created: list[str] = []
    for raw in titles:
        title = (raw or "").strip()
        if not title:
            continue
        # The ONE capture path, with a parent: row, assignee, activity and
        # the `pm.task.created` event come from `create_personal_task`.
        child = await create_personal_task(
            db, email, project_id, root, str(status.id), {
                "title": title,
                "parent_task_id": str(parent.id),
                "source": source,
                # R5: the tenant travels with the row, read off the parent it
                # hangs from rather than inferred later.
                "organization_id": getattr(parent, "organization_id", None),
            }, dict(overlay) if overlay else None)
        created.append(str(child.id))
    if created:
        # Subtask membership is a satellite of the PARENT (WS-27ae / P-27):
        # its `{done, total}` changed and no statement above touched its row.
        await touch_task(db, str(parent.id))
    return created


async def _organize(
    db: Any, vis: Any, email: str, task: Any, payload: OrganizeIn,
    moved_subtasks: list[str] | None = None,
    created_steps: list[tuple[str, list[Saved]]] | None = None,
    *, user: Any, members_added: list[dict[str, str]] | None = None,
) -> tuple[str, ThreadMarkedDone | None]:
    """Apply one decision to ``task`` inside the caller's transaction.

    Returns the EFFECTIVE disposition written, and the email thread that a
    do-now marked Done, or None. The caller hands that one on after its commit
    (:func:`complete_for_member`).

    The order below is the order the guards must see things in: the move first,
    so the assign guard judges the DESTINATION; then the shared deadline; then
    my overlay; then the children, which inherit the project the move chose.
    """
    task_id = str(task.id)
    disposition = _validate_decision(payload)
    delegated = _is_delegated(payload)
    if delegated:
        disposition = "WAITING"

    # ── 1. Where it lives, and who owns it — through the ONE move seam ─────
    #
    # `kind="project"` mints a child of my personal root named for the
    # outcome and files the task there. A task that lives on a TEAM board is
    # refused by `assert_move_keeps_privacy` inside `move_task_in` (D62: a
    # move into a private tree takes the task off the board with no record),
    # and the refusal rolls the freshly minted child back with it.
    project_id = payload.project_id
    if payload.kind == "project":
        if delegated:
            # A private child is where a project outcome lives, and the
            # assign guard refuses a colleague there. Say so before minting
            # one, in the words the Clarify card shows.
            raise HTTPException(
                status_code=400,
                detail="A delegated task cannot become a private project. "
                       "Choose Next and pick a project to delegate into.",
            )
        child = await ensure_personal_child(db, email, payload.outcome or "")
        project_id = str(child.id)
    who = None
    if delegated and payload.assignee is not None:
        who = (payload.assignee.email or payload.assignee.name).strip().lower()
    dest = project_id if project_id and project_id != str(task.project_id) else None
    move = MoveTask(
        project_id=dest,
        # S6g — the promote answers ride the same MoveTask the route builds,
        # so the required-field guard judges them inside this transaction.
        # They mean something only when the task changes project.
        custom_fields=payload.custom_fields if dest else None,
        assignees=[who] if who else None,
        # D-PM-38 decision 4. Means something only when the task changes
        # project, which `move_task_in` checks itself.
        include_subtasks=bool(payload.include_subtasks and dest),
    )
    if move.project_id or move.assignees is not None:
        shifted = await move_task_in(
            db, vis, task, move, by=email, user=user,
        )
        if moved_subtasks is not None:
            # D-PM-38 — the caller emits one "moved" event per subtask.
            moved_subtasks.extend(shifted.get("subtask_ids", []))
        # PJM-4: the route tells the client who joined the project.
        (members_added if members_added is not None else []).extend(
            shifted.get("members_added", []))
        task = await load_visible_task(db, vis, task_id)

    # ── 2. The shared facts — one deadline, one estimate, on the task ───────
    #
    # ⚠️ D77: a DELEGATION never replaces a deadline the task already has.
    # The deadline is the team's. A date on the delegate decision is the
    # delegator's wish, and the promise the delegate makes is `expected_by`
    # (theirs to state, never copied). A task with no deadline yet takes the
    # date, because then nobody's deadline is overwritten. To move an
    # existing deadline the member edits Due in the shared body.
    shared: dict[str, Any] = {}
    if (payload.due_at or "").strip() and not (
        delegated and getattr(task, "due_at", None) is not None
    ):
        shared["due_at"] = await stored_due(db, email, payload.due_at)
    if payload.time_estimate_mins is not None:
        # D77: the one estimate. The clarify card's Estimate is the same
        # field People capacity and analytics read.
        shared["estimate_mins"] = payload.time_estimate_mins
    if shared:
        # ARC-2b: a date or an estimate is the team's, so an archived project
        # refuses it (409). The overlay writes below stay open, except a
        # reopen, which `reopen_if_closed` refuses before its event.
        await assert_task_project_open(db, task)
        # The way `patch_task` writes them: the row, then what actually moved
        # through the ONE field_change door, so the timeline shows the
        # deadline and the estimate an organize set (D77 repair).
        after = await update_row(db, "pm_tasks", task_id, shared)
        changes = diff_changes(task, after, _TRACKED_TASK_FIELDS)
        if changes:
            await record_field_change(
                db, created_by=email, task_id=task_id, changes=changes,
            )
        task = after

    # ── 3. My overlay ───────────────────────────────────────────────────────
    marked: ThreadMarkedDone | None = None
    if payload.kind == "do-now":
        # Completed for the PROJECT, then the two-minute marker on my view.
        # Writing DONE onto the overlay alone would leave the board open
        # (§13.5a decision 1). ARC-2b: the status is the project's, so an
        # archived project refuses it. `complete_for_member` is the one completion
        # path: it emits the status event and closes an email thread too.
        await assert_task_project_open(db, task)
        _moved, marked = await complete_for_member(db, task, email)
    values: dict[str, Any] = {
        "disposition": disposition,
        "next_action": (payload.next_action or "").strip() or None,
        "context": payload.context,
        "energy": payload.energy,
        "is_two_minute": payload.kind == "do-now",
        # Written on EVERY decision, as `items.py` did: a re-clarify from
        # "calendar" to "next" must drop the hard date, or the task stays
        # pinned to a day nobody chose.
        "is_hard_date": payload.kind == "calendar",
        "clarified_at": now(),
    }
    if delegated and payload.assignee is not None:
        # No `expected_by`: `due_at` is the task's own deadline, written above.
        # NULL means nobody promised, and the overdue line reads `due_at` live
        # (settled 2026-08-02, task_manager_app.md §13.4).
        values["waiting_on"] = {
            "name": payload.assignee.name, "email": payload.assignee.email,
        }
        values["delegated_at"] = now()
        # The delegator's day keeps no block for work they handed away. The
        # planner's `carry_forward` also refuses WAITING rows, so a block that
        # somehow survived cannot roll into tomorrow either.
        values["scheduled_start"] = None
        values["scheduled_end"] = None
    # D77 — INBOX, NEXT or WAITING on a closed task reopens it for the board.
    await reopen_if_closed(db, task, email, disposition)
    await _upsert_personal(db, task_id, email, values)

    # ── 4. The steps — children of the task where it now lives ─────────────
    if payload.subtasks:
        made = await _add_subtasks(db, email, task, payload.subtasks,
                                   source=acting_task_source(user, "manual"))
        if created_steps is not None:
            created_steps.extend(step_texts(made, payload.subtasks))
    return disposition, marked


@router.post("/my/tasks/{task_id}/organize")
async def organize_my_task(
    task_id: str, payload: OrganizeIn, background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Apply one clarify decision — ONE transaction (WS-39 S6a).

    The Tasks app's Clarify card ends in one of eight decisions, and each is
    several writes: my overlay, the task's deadline, its assignees, a move,
    children. Sent as separate requests they can fail between each other and
    leave a task half-clarified — WAITING with nobody assigned, or assigned
    with nobody waiting. One request, one transaction, or nothing.

    ``kind == "project"`` mints a child of the personal root
    (:func:`ensure_personal_child`) named for the outcome. Answers in
    ``/my/inbox``'s shape. A do-now closes the task as the tick does, so the
    labels of its email thread follow after the commit (task 6520).
    """
    from gateway.routes.tasks.email_link import queue_label_step

    email = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        title = str(getattr(task, "title", "") or "")
        before = str(getattr(task, "project_id", "") or "")
        moved_subtasks: list[str] = []
        created_steps: list[tuple[str, list[Saved]]] = []
        members_added: list[dict[str, str]] = []
        disposition, marked = await _organize(
            db, vis, email, task, payload, moved_subtasks=moved_subtasks,
            created_steps=created_steps, user=user, members_added=members_added,
        )
        result = await _read_my_task(db, email, task_id, reader=vis)
        if members_added:
            # PJM-4 (rule 10): the client says who joined the project.
            result["members_added"] = members_added
        if (str(result.get("project_id") or "") != before) or created_steps:
            home = await finished_home(db, vis, [task_id])
            if home is not None:
                result["finished_project"] = home
    _log_filing(payload.filed)
    queue_label_step(background, marked)
    # S6g — a decision that changed the project IS a move, and says so the
    # way `POST /tasks/{id}/move` does. Automations bound to "Task moved"
    # (`workflows/catalog.py`) never heard a promote from Clarify before.
    moved = str(result.get("project_id") or "") != before

    # Teach the clarification memory from the COMMITTED decision — the block
    # above has committed. Fire-and-forget and best-effort, so it never slows
    # or breaks organize (the same call `items.py` makes).
    from gateway.routes.tasks.task_memory import remember_decision_background
    remember_decision_background(
        title=title,
        disposition=disposition,
        next_action=(payload.next_action or "").strip() or None,
        owner=(payload.assignee.name if payload.assignee else None),
        project=(
            payload.outcome.strip()
            if payload.kind == "project" and payload.outcome else None
        ),
        context=payload.context,
    )
    await emit("pm.task.updated", {"task_id": task_id})
    if moved:
        await emit("pm.task.moved", {"task_id": task_id})
    for child_id in moved_subtasks:
        await emit("pm.task.moved", {"task_id": child_id})
    # WS-57 TR-5 — the new steps' titles, as `add_my_steps` reads them.
    await link_from_text(user, created_steps)
    return result


class StepsIn(BaseModel):
    titles: list[str]


@router.post("/my/tasks/{task_id}/subtasks", status_code=201)
async def add_my_steps(
    task_id: str, payload: StepsIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Add steps under a task from My Tasks (D-PM-38, Subtasks S4).

    The same helper organize calls, so the two ways of adding a step from
    My Tasks agree: each step is self-assigned, lands in the parent's lane
    when that lane is open, and states NEXT when I stated NEXT on the parent.
    Before S4 the checklist wrote each step through ``POST /tasks`` with no
    status, so a step took the first lane and read SOMEDAY.

    The parent is read through the visibility the organize door uses
    (``load_visible_task``), which admits a task I reach by assignment. That
    reach is intended: an assignee adds steps under their own work, as
    organize lets them. A parent I cannot see answers 404 and writes nothing.
    Answers ``{created: [ids]}`` in the order given.
    """
    email = actor(user).lower()
    titles = [t for t in (payload.titles or []) if (t or "").strip()]
    if not titles:
        raise HTTPException(status_code=422, detail="A step needs a title.")
    # Bounded for the reason the batch capture is (`MAX_BATCH`).
    if len(payload.titles or []) > MAX_BATCH:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_BATCH} steps per request; "
                   f"got {len(payload.titles)}.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        parent = await load_visible_task(db, vis, task_id)
        # `create_personal_task` emits `pm.task.created` for each step.
        created = await _add_subtasks(db, email, parent, titles,
                                      source=acting_task_source(user, "manual"))
        home = await finished_home(db, vis, created)
    # WS-57 TR-5 — each step's title. `_add_subtasks` skips a blank title and
    # keeps the order, so the ids pair with the titles that are not blank.
    await link_from_text(user, step_texts(created, titles))
    return {"created": created, **({"finished_project": home} if home else {})}


class DeferIn(BaseModel):
    until: str


@router.post("/tasks/{task_id}/defer")
async def defer_task(
    task_id: str, payload: DeferIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Hide a task from my inbox until a date. Mine only — the team's board is
    unaffected, because deferring is a statement about my attention, not about
    the work. It writes SOMEDAY, which is not an actionable disposition, so a
    defer never reopens a finished task (D77 choice 3, `OPEN_DISPOSITIONS`)."""
    email = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_task(db, vis, task_id)
        row = await _upsert_personal(db, task_id, email, {
            "defer_until": payload.until, "disposition": "SOMEDAY",
        })
        return _personal_to_dict(row)


@router.post("/tasks/{task_id}/nudge")
async def nudge_task(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Tell the person I am waiting on that I am waiting on them.

    WS-27bk wave 6, spec §9.12.9, H-113. Migration 188 shipped the four
    Waiting-For columns and the Tasks app has drawn them since — including
    "nudged 3d ago". Nothing ever wrote `last_nudged_at`, because the act that
    should write it did not exist. This is that act.

    ⚠️ **IN-APP, and only in-app.** It writes one `pm_notifications` row through
    the shared `notify()`, the same path a mention and an assignment take. An
    OUTWARD nudge — mail, WhatsApp — is Action-Broker work and owner-gated
    (CLAUDE.md §3a rule 3). Two comments in the tree said "the nudge" was
    owner-gated without saying which one they meant, and this slice corrects
    both rather than leaving the reader to guess.

    ⚠️ **Explicit, never automatic.** §9.12.9: "A follow-up that always pings
    somebody is a tool people stop using." Nothing here runs on a timer. A
    member presses it, or nobody is told anything.

    ⚠️ **The stamp follows the NOTIFICATION, not the request.** If the person
    cannot open the task, `notify` delivers nothing — and stamping
    `last_nudged_at` anyway would draw "nudged just now" beside a chase that
    reached nobody. So the write is conditional and the refusals come back in
    the body for the surface to show.
    """
    email = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)

        # D77 — a finished task has nobody left to chase. The lane decides
        # completion, so a closed lane refuses whatever the overlay says.
        lane = (await db.execute(
            text("SELECT category FROM pm_task_statuses WHERE id = CAST(:sid AS uuid)"),
            {"sid": str(task.status_id)},
        )).fetchone()
        if lane is not None and getattr(lane, "category", None) in CLOSING_CATEGORIES:
            raise HTTPException(
                status_code=409,
                detail="This task is done. There is nobody to chase.",
            )

        stored = (await db.execute(
            text(
                "SELECT waiting_on, disposition FROM pm_task_personal "
                "WHERE task_id = CAST(:tid AS uuid) AND member_email = :who"
            ),
            {"tid": task_id, "who": email},
        )).fetchone()
        # A chase needs a delegation: my stated WAITING, or a delegation
        # record. Being one of several assignees is not waiting on the rest.
        delegated = stored is not None and (
            getattr(stored, "disposition", None) == "WAITING"
            or bool(getattr(stored, "waiting_on", None))
        )
        # D77 — the nudge goes to whoever holds the task NOW: its assignees
        # minus me, through the same rule the Waiting-For list draws
        # (`waiting_on_for`). Reassign it in Projects and the nudge follows.
        holders = (await db.execute(
            text(
                "SELECT assignee, assigned_at FROM pm_task_assignees "
                "WHERE task_id = CAST(:tid AS uuid)"
            ),
            {"tid": task_id},
        )).fetchall()
        # Ordered and filtered here rather than in SQL, so the order is the
        # one `_MY_TASKS_SQL`'s `other_assignees` uses, spelled once in Python.
        others = [
            str(r.assignee) for r in sorted(
                holders,
                key=lambda r: (str(getattr(r, "assigned_at", "") or ""),
                               str(r.assignee)),
            )
            if str(r.assignee).lower() != email
        ]
        waiting_on = waiting_on_for(
            others, from_jsonb(getattr(stored, "waiting_on", None)),
        )
        if not delegated:
            waiting_on = None
        if not waiting_on:
            # 409, not 422: the payload is fine, the STATE is not. There is
            # nobody to chase because this task is not delegated.
            raise HTTPException(
                status_code=409,
                detail="You are not waiting on anybody for this task.",
            )

        who = str(waiting_on.get("email") or "").strip().lower()
        if not who:
            raise HTTPException(
                status_code=409,
                detail="The person you are waiting on has no email to notify.",
            )
        # ⚠️ Said by name rather than left to `notifiable`, which drops an agent
        # silently and would report "nobody was told" with no reason.
        # `pm_notifications_recipient_is_human` refuses the row anyway.
        if who.startswith("agent:"):
            raise HTTPException(
                status_code=409,
                detail="An agent has no inbox to nudge. Agents are handed work "
                       "by dispatch, not by a notification.",
            )

        sent = await notify(
            db, recipients=[who], kind="nudge", task_id=task_id,
            actor_id=email, excerpt=(task.title or "")[:EXCERPT_CHARS],
        )

        stamped: Any = None
        if sent["notified"]:
            stamped = await _upsert_personal(
                db, task_id, email, {"last_nudged_at": now()},
            )

    if sent["notified"]:
        # WS-58 MD-5a — after the commit: the nudge is a new notification in
        # the feed of the person it reached, and it emits no `pm.*` event.
        await bump_my_day(user.organization_id, who)
    return {
        **sent,
        # None until somebody was actually told, so the surface can draw
        # "nudged …" from the same fact the stamp records.
        "last_nudged_at": (
            _iso(stamped, "last_nudged_at") if stamped is not None else None
        ),
    }


# -- Areas: a member's own categories (WS-39 S6b) ----------------------------
#
# An **Area** is a child of the personal root carrying `personal_owner`. That
# is the whole shape, and migration 191 is what makes it work: before it,
# `personal_owner` was unique across every row, so it could only ever mark a
# root. 191 re-keyed the index onto the root, and the column now means
# *private to this person at any depth*.
#
# **Why this slice exists**, and it is not symmetry with the Projects app.
# H-29 says it in as many words: the S3b backfill CREATES Areas from a
# member's old local projects, and the owner may not arm it until the app can
# rename or delete one. Otherwise a member wakes to categories they did not
# make and cannot remove. These four routes are the precondition on the
# cutover, not a convenience beside it.
#
# WARNING: authorization here is the LOOKUP, not a check after it. Every route
# resolves the caller from the session and finds the Area by
# `(personal_owner = me, and it has a parent)`. Somebody else's Area is not
# refused, it is NOT FOUND, because the query never had a way to reach it.
# There is deliberately no `?member=`, matching this module's header rule.

#: Long enough for "Home: renovation and council paperwork", short enough that
#: a sidebar row cannot become a text file.
AREA_NAME_MAX = 120


class AreaIn(BaseModel):
    name: str


def _clean_area_name(raw: str) -> str:
    name = (raw or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="An area needs a name.")
    if len(name) > AREA_NAME_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"An area name is at most {AREA_NAME_MAX} characters.",
        )
    return name


def _area_to_dict(row: Any, open_tasks: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(row.id),
        "name": row.name,
        "archived": getattr(row, "archived_at", None) is not None,
    }
    if open_tasks is not None:
        out["open_tasks"] = int(open_tasks)
    return out


async def _load_my_area(db: Any, email: str, area_id: str) -> Any:
    """One Area of mine, or 404.

    The two predicates together ARE the authorization. `personal_owner` says
    the row is private to me, and `parent_project_id IS NOT NULL` says it is a
    category rather than my root — so this can never return the root itself
    and let a rename or a delete reach it.
    """
    row = (await db.execute(
        text(
            "SELECT * FROM pm_projects "
            " WHERE id = CAST(:aid AS uuid) "
            "   AND lower(personal_owner) = :who "
            "   AND parent_project_id IS NOT NULL"
        ),
        {"aid": area_id, "who": email},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No such area")
    return row


@router.get("/my/areas")
async def list_my_areas(
    include_archived: bool = False,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """My categories, with how much live work each holds.

    The count is `open_tasks` rather than every task, because the question a
    sidebar answers is "is there anything here for me". A category whose work
    is all done should read as empty.
    """
    email = actor(user).lower()
    # H-444 gap 4: a dispatched run reads no personal project of its member.
    if getattr(user, "run_agent", None):
        return {"rows": [], "total": 0}
    async with _tenant_session() as db:
        root = await _load_personal_project(db, email)
        if root is None:
            return {"rows": [], "total": 0}
        clause = "" if include_archived else " AND p.archived_at IS NULL"
        rows = (await db.execute(
            text(
                "SELECT p.*, ( "
                "   SELECT count(*) FROM pm_tasks t "
                "     JOIN pm_task_statuses s ON s.id = t.status_id "
                "    WHERE t.project_id = p.id "
                "      AND t.archived_at IS NULL "
                "      AND s.category <> 'done' "
                # §9.8.5a: a finished Area holds no work for the member now.
                f"      AND {on_lists_clause('t', org=SESSION_ORG)} "
                " ) AS open_tasks "
                "  FROM pm_projects p "
                " WHERE p.parent_project_id = CAST(:root AS uuid) "
                "   AND lower(p.personal_owner) = :who "
                + clause +
                # The id breaks a tie of the name: the chat pages this list.
                " ORDER BY lower(p.name), p.id"
            ),
            {"root": str(root.id), "who": email},
        )).fetchall()
    return {
        "rows": [_area_to_dict(r, getattr(r, "open_tasks", 0)) for r in rows],
        "total": len(rows),
    }


@router.post("/my/areas", status_code=201)
async def create_my_area(
    payload: AreaIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Mint a category under my personal root.

    WARNING: `owns_statuses` is FALSE, and that is load-bearing. An Area
    inherits its root's four lanes, so a task moved between two of my Areas
    keeps its status. A category that owned its own set would strand every
    task the moment it moved — the defect `move_node` had to grow
    `remap_task_statuses` to repair.
    """
    email = actor(user).lower()
    name = _clean_area_name(payload.name)
    async with _tenant_session() as db:
        # Creating an Area can be the first use of the personal tree, so the
        # root may not exist yet. Reusing `ensure_personal_project` keeps ONE
        # place that decides what a personal root looks like, and it seeds the
        # lanes this Area is about to inherit.
        root = await ensure_personal_project(db, email)
        # ONE lookup and ONE mint, shared with `organize` kind=project
        # (`ensure_personal_child`). Here a name that already exists is a
        # refusal; there it is a reuse. The helpers carry the rule that is
        # the same in both: the owner, the inherited lanes, the grant row.
        if await find_personal_child(db, email, root, name) is not None:
            raise HTTPException(
                status_code=409,
                detail=f"You already have an area called {name}.",
            )
        area = await mint_personal_child(db, email, root, name)
        result = _area_to_dict(area, 0)
    await emit("pm.project.created", {"project_id": result["id"], "name": name})
    return result


@router.patch("/my/areas/{area_id}")
async def rename_my_area(
    area_id: str, payload: AreaIn,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Rename one. It is the only field an Area has."""
    email = actor(user).lower()
    name = _clean_area_name(payload.name)
    async with _tenant_session() as db:
        area = await _load_my_area(db, email, area_id)
        # The same lookup as create's 409, but not the area itself, so a
        # change of case on its own name still goes through.
        root = await _load_personal_project(db, email)
        twin = (
            await find_personal_child(db, email, root, name)
            if root is not None else None
        )
        if twin is not None and str(twin.id) != str(area.id):
            raise HTTPException(
                status_code=409,
                detail=f"You already have an area called {name}.",
            )
        await db.execute(
            text(
                "UPDATE pm_projects SET name = :name, updated_at = now() "
                " WHERE id = CAST(:aid AS uuid)"
            ),
            {"name": name, "aid": str(area.id)},
        )
        after = await _load_my_area(db, email, area_id)
        result = _area_to_dict(after)
    await emit("pm.project.updated", {"project_id": area_id})
    return result


@router.delete("/my/areas/{area_id}")
async def remove_my_area(
    area_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Remove a category, without removing what is in it.

    Two outcomes, and the row count decides which:

    - **Empty** — no child node and no task in the whole subtree (any
      status, archived too): the row goes. A category somebody made by accident should
      not leave a tombstone in their own sidebar.
    - **Holds tasks** — ARCHIVED, never deleted. `pm_tasks.project_id` is what
      a task lives on, so deleting the project would take the work with it, or
      refuse on the foreign key. The member asked to tidy a list, not to lose
      a month of captures.

    The response says which happened, because "deleted" and "archived" are
    different promises and the UI has to tell the truth about them.
    """
    email = actor(user).lower()
    bells: list[str] = []
    async with _tenant_session() as db:
        area = await _load_my_area(db, email, area_id)
        # Counted BEFORE the write, for `archive_node`'s reason: afterwards the
        # honest number is unobtainable.
        held = int((await db.execute(
            text(
                "SELECT count(*) FROM pm_tasks "
                " WHERE project_id = CAST(:aid AS uuid)"
            ),
            {"aid": str(area.id)},
        )).scalar() or 0)
        # The whole subtree, because `parent_project_id` and
        # `pm_tasks.project_id` are ON DELETE CASCADE: a hard delete takes
        # every child node and every task below it, of any status, archived
        # too. The area is deletable only when the subtree is just itself
        # and holds no task.
        below = (await db.execute(
            text(
                "WITH RECURSIVE sub AS ( "
                "  SELECT id FROM pm_projects WHERE id = CAST(:aid AS uuid) "
                "  UNION ALL "
                "  SELECT c.id FROM pm_projects c JOIN sub ON c.parent_project_id = sub.id "
                ") SELECT (SELECT count(*) FROM sub) - 1 AS nodes, "
                "         (SELECT count(*) FROM pm_tasks t WHERE t.project_id IN "
                "            (SELECT id FROM sub)) AS tasks"
            ),
            {"aid": str(area.id)},
        )).fetchone()

        if held == 0 and int(below.nodes or 0) == 0 and int(below.tasks or 0) == 0:
            await db.execute(
                text("DELETE FROM pm_projects WHERE id = CAST(:aid AS uuid)"),
                {"aid": str(area.id)},
            )
            outcome = "deleted"
        else:
            stamped = (await db.execute(
                text(
                    "UPDATE pm_projects "
                    "   SET archived_at = now(), "
                    "       archived_root_id = CAST(:aid AS uuid) "
                    " WHERE id = CAST(:aid AS uuid) AND archived_at IS NULL"
                ),
                {"aid": str(area.id)},
            )).rowcount or 0
            outcome = "archived"
            if stamped:
                # SW-18h (task 6006). The archive stamps only the area row, and
                # no task row is written. A task that waits for review stays as
                # it is, but both decisions refuse it in an archived project.
                # So its bell asks no more. `tree.unarchive_node` sends the bell
                # again. Imported here: `tree` and `agent_review` import this
                # package, as `tree` does for `agent_runs`.
                from gateway.routes.projects.agent_review import close_review_bells_many
                from gateway.routes.projects.tree import _WAITING_IN_SUBTREE_SQL

                waiting = (await db.execute(
                    text(_WAITING_IN_SUBTREE_SQL.format(
                        sub="SELECT CAST(:pid AS uuid)", open_nodes="",
                    )),
                    {"pid": str(area.id)},
                )).fetchall()
                bells = await close_review_bells_many(db, [str(r.id) for r in waiting])
        # Attached to the ROOT, not to the area, and for both outcomes. A
        # hard delete leaves nothing to hang it on — `record_activity` refuses
        # an entry that names neither a task nor a project, which is right —
        # and an archived area's own timeline is filed away with it. The
        # member's root is the one timeline that survives either way, so
        # "Area 'Scratch' deleted" stays findable.
        await record_activity(
            db, activity_type="system", created_by=email,
            project_id=str(area.parent_project_id),
            body=f"Area '{area.name}' {outcome}",
        )
    if bells:
        # SW-18h. After the commit, move the My Day of each member whose bell
        # closed. Imported here: `agent_runs` imports the projects package.
        from gateway.routes.projects.agent_runs import bump_cleared

        await bump_cleared(user, bells)
    await emit(f"pm.project.{outcome}", {"project_id": area_id})
    return {"id": area_id, "outcome": outcome, "tasks": held}
