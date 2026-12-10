"""Projects · notifications — somebody hears about it (WS-27j).

Spec: ``project-docs/specs/project_management_app.md`` §11.2 item 2.

    GET  /projects/notifications          → {rows, total, unread}
    POST /projects/notifications/read     → mark some, or all, read

Producers live at the write sites that cause them — ``set_assignees`` and
``add_comment`` call :func:`notify` — rather than in a listener over the event
bus. The bus is best-effort by construction (``core.emit`` swallows failures so
a broken workflow can never fail a task edit), and "you were assigned this" is
not something we may drop on the floor. Agent dispatch is on the bus because a
missed run is recoverable; a missed notification is invisible.

**Three rules, each of which is the whole point of a rule:**

1. **Never notify the actor.** A tool that pings you about your own click is a
   tool people mute, and a muted bell notifies nobody about anything.
2. **Never notify an agent.** Agents are handed work by the dispatch sink,
   which starts a run. A row addressed to ``agent:<name>`` would sit unread
   forever and inflate a badge nobody could clear.
3. **Never notify somebody who cannot open it.** The notification carries the
   task's title, so delivering one to a person outside the project's grant
   closure leaks that title — and lands them on a 404 if they click. The
   comment still posts; the response names who was skipped, because silently
   dropping a mention would let the author believe a colleague was pulled in.
"""

from __future__ import annotations

import logging
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.mentions import mention_targets, new_mentions  # noqa: F401 — the route modules
from fastapi import Depends, Query
from gateway.routes.projects.core import (
    Page,
    _tenant_session,
    actor,
    insert_row,
    resolve_visibility,
    resolve_visibility_for,
    router,
    task_visibility_clause,
)

# `watchers` imports only from `core`, so this direction adds no cycle.
from gateway.routes.projects.watchers import project_chain_watchers
from pydantic import BaseModel
from sqlalchemy import text

#: The kinds a row may carry, mirrored from the CHECK on `pm_notifications.kind`
#: and pinned by `test_projects_notifications`. `assigned` is the one that
#: matters most — §11.2's complaint is literally "assignment is silent".
#:
#: ⚠️ **This tuple and the CHECK are ONE rule in two places.** A kind added here
#: alone raises `IntegrityError` on the insert, which reads as a 500 rather than
#: as a missing migration. The CHECK started in 152 and migration 214 widened it
#: for `nudge`. `test_projects_nudge.py` reads BOTH files and fails when they
#: disagree, so the pair cannot drift again.
#:
#: `nudge` is the in-app half of the follow-up (§9.12.9, WS-27bk wave 6): I am
#: waiting on you, and I am telling you so, once, on purpose. An OUTWARD nudge —
#: mail or WhatsApp — is Action-Broker work and owner-gated, and is not this.
#:
#: `agent_question` (WS-55 EA-12a, the `pm_agent_runs` migration) is the
#: question an outside agent asks on a task (`agent_runs.py`, spec
#: external_agent_access.md §12.1). The actor is the run's `mcp:<slug>`, so
#: the run's member hears it too.
#:
#: `decision` (WS-ALN ALN-2a, the `pm_decisions` migration) is a question with
#: named options for one named person (`decisions.py`, spec
#: project_alignment.md §3.2). Only the decider hears it.
#:
#: `agent_review` (WS-MCP SW-18c, migration 668) is the bell of the reviewer
#: when an agent's done starts a wait for review (`agent_review.record_request`,
#: spec agent_coordination.md SW-18c G3). The reviewer hears it, else the
#: nearest lead. It is NOT in `_PUSHED_KINDS`, so it sends no web push.
NOTIFICATION_KINDS: tuple[str, ...] = (
    "assigned", "mention", "comment", "nudge", "agent_question", "decision",
    "agent_review",
)

#: PUSH-ASK (task 4960): the bell kinds that may plan a web push. The class
#: rule of `reach/interrupt_push.PUSHED` decides which of them do, and
#: `test_interrupt_push.py` pins the two to each other. A literal here keeps
#: the import of `reach` out of each `notify` of a `comment`.
_PUSHED_KINDS: frozenset[str] = frozenset({"agent_question", "decision", "assigned", "mention"})

#: How much of a comment a notification quotes. Long enough to know whether it
#: needs you, short enough that the bell is a list rather than a reading task.
EXCERPT_CHARS = 160

#: An @mention is an @ followed by an ADDRESS, not by a name.
#:
#: Names stopped being unique in migration 148 — deliberately, because two real
#: people share one. So `@Priya` has no answer, and picking one of the two
#: Priyas would notify the wrong person about work that is not theirs. The
#: address is the join key everywhere else in this app (`pm_task_assignees`,
#: the People Center's `lower(email)` index), and it is the join key here.
#:
#: The UI's picker inserts the address, so nobody types this by hand. The parser
#: is `acb_common.mentions`, because the card of a chat tool reads it too.


class NotificationModel(BaseModel):
    id: str
    recipient: str
    kind: str
    task_id: str
    activity_id: str | None = None
    actor: str
    excerpt: str | None = None
    created_at: Any = None
    read_at: Any = None
    # Joined for the list, so the bell can render without N round trips.
    task_title: str | None = None
    task_number: int | None = None
    project_id: str | None = None


class ReadIn(BaseModel):
    """Which rows to mark read.

    ``all`` rather than an unbounded id list for the common case: "clear the
    bell" is one action, and making the client enumerate every unread row turns
    it into a paginated loop that silently misses whatever arrived mid-scroll.
    """
    ids: list[str] = []
    all: bool = False


# ── Producing ───────────────────────────────────────────────────────────────

def excerpt_of(body: str | None) -> str | None:
    """A single-line snippet, ellipsised.

    Newlines collapse because the bell renders one line per row: a comment
    whose first line is blank would otherwise show as an empty notification.
    """
    text_ = " ".join((body or "").split())
    if not text_:
        return None
    if len(text_) <= EXCERPT_CHARS:
        return text_
    return text_[: EXCERPT_CHARS - 1].rstrip() + "…"


def notifiable(recipients: object, *, exclude: str) -> list[str]:
    """The people a notification may be addressed to, lowercased and sorted.

    Applies rules 1 and 2 — drop the actor, drop agents — and nothing else.
    Pure, because these are the two filters most likely to be quietly broken by
    a later edit and the cheapest to prove.
    """
    skip = (exclude or "").strip().lower()
    out = {
        clean
        for raw in (recipients or ())
        if (clean := (raw or "").strip().lower())
        and not clean.startswith("agent:")
        and clean != skip
    }
    return sorted(out)


async def deliverable(db: Any, recipients: list[str], task_id: str) -> list[str]:
    """Of these people, the ones who can actually open this task (rule 3).

    Uses ``task_visibility_clause`` — the SAME predicate ``list_tasks`` and
    ``load_visible_task`` use — and that is the whole point rather than a tidy
    detail. There are **two** ways to see a task: a grant on its project, or
    being an assignee of it. This function originally checked only the first,
    so anybody assigned work in a project they hold no grant on was judged
    undeliverable — they could open the task, and the assignment that put them
    on it notified nobody, while the response told the assigner they could not
    see it. That is precisely the silent assignment WS-27j exists to end, still
    open for the most common case in a grant-scoped app: delegating outward.

    One visibility resolution per recipient. That is N queries for N people,
    and it is the right trade: the alternative is a single clever join that
    re-implements the grant closure, and the closure already has exactly one
    implementation. Comments name two or three people, not two hundred.
    """
    allowed: list[str] = []
    for who in recipients:
        vis = await resolve_visibility_for(db, who)
        row = (await db.execute(
            text(
                "SELECT 1 FROM pm_tasks t "
                "WHERE t.id = CAST(:tid AS uuid) "
                f"AND {task_visibility_clause(vis)} LIMIT 1"
            ),
            {"tid": task_id, **vis.params},
        )).fetchone()
        if row is not None:
            allowed.append(who)
    return allowed


async def grant_holders(db: Any, recipients: list[str], task_id: str) -> list[str]:
    """Of these people, the ones who open this task through a GRANT alone.

    WS-55 MCP-G2, fix round 1. This is NOT a second copy of "who can see a
    task": :func:`deliverable` answers that, with both arms, and
    ``test_deliverable_asks_the_one_visibility_predicate_not_a_second_one``
    holds it there. This asks a different question: who could open the task
    BEFORE anybody assigned them to it. An outside agent may assign only such
    a person (``tasks._refuse_agent_assignees``), because an assignment opens
    the task to its assignee, and an agent that leaned on the assignee arm
    could show a task to anybody that text in a task named.

    The grant arm is ``Visibility.project_clause``, the same project set that
    ``task_visibility_clause`` reads, under the task's tenant. So it counts a
    grant to the person, to an ``org`` subject or to one of the person's
    ``group:<slug>`` subjects, on the project or on a parent of it. For a
    ``data:org:read`` holder it counts every project of the tenant that is
    not sealed and not somebody's personal space. A person with no active
    ``app_user`` row in this organization resolves no tenant, so the answer
    leaves them out.
    """
    allowed: list[str] = []
    for who in recipients:
        vis = await resolve_visibility_for(db, who)
        row = (await db.execute(
            text(
                "SELECT 1 FROM pm_tasks t "
                "WHERE t.id = CAST(:tid AS uuid) "
                "AND t.organization_id = CAST(:vis_org AS uuid) "
                f"AND {vis.project_clause('t.project_id')} LIMIT 1"
            ),
            {"tid": task_id, **vis.params},
        )).fetchone()
        if row is not None:
            allowed.append(who)
    return allowed


#: The active members of one tenant, for :func:`project_grant_holders`.
_TENANT_MEMBERS_SQL = (
    "SELECT lower(email) AS email FROM app_user"
    " WHERE status = 'active' AND organization_id = CAST(:org AS uuid)"
)


async def project_grant_holders(
    db: Any, project_ids: list[str], organization_id: str | None,
) -> dict[str, frozenset[str]]:
    """For each project, the active members of the tenant who open it through
    a GRANT alone.

    WS-55 MCP-G1, fix round 1. The project form of :func:`grant_holders`,
    with the same predicate: ``Visibility.project_clause`` of each member,
    resolved by ``resolve_visibility_for``. So it counts a grant to the
    person, to ``org`` or to a ``group:<slug>`` of the person, on the project
    or on a parent of it, and every project for a ``data:org:read`` holder.
    ``move._move_audience`` compares the sets of the source and of the
    destination of an agent's move, so an agent never widens who sees a task.
    It reads the members once, then the visibility and one row for each member.
    """
    found: dict[str, set[str]] = {str(p): set() for p in project_ids}
    if not found or not organization_id:
        return {p: frozenset() for p in found}
    members = (await db.execute(
        text(_TENANT_MEMBERS_SQL), {"org": organization_id},
    )).fetchall()
    for who in sorted({str(m.email) for m in members if getattr(m, "email", None)}):
        vis = await resolve_visibility_for(db, who)
        rows = (await db.execute(
            text(
                "SELECT p.id FROM pm_projects p "
                "WHERE p.id = ANY(CAST(:pids AS uuid[])) "
                "AND p.organization_id = CAST(:vis_org AS uuid) "
                f"AND {vis.project_clause('p.id')}"
            ),
            {"pids": sorted(found), **vis.params},
        )).fetchall()
        for row in rows:
            found.setdefault(str(row.id), set()).add(who)
    return {p: frozenset(v) for p, v in found.items()}


#: How many addresses one answer of :func:`project_audience` names.
AUDIENCE_SAMPLE = 8


async def project_audience(
    db: Any, project_id: str, organization_id: str | None, *,
    people: list[str], beyond: str = "",
) -> dict[str, Any]:
    """Who opens *project_id*, for the card of a chat in a held chat (RX-1).

    ``project_grant_holders`` is the one predicate, so this answer and the move
    guard of an outside agent (``move._move_audience``) cannot disagree.
    ``without_access`` is the part of *people* that the grant arm does not reach:
    an assignment opens the task to them. ``gains`` is who opens the project and
    does not open *beyond*: a move from *beyond* opens the task to them.
    """
    ids = [project_id, *([beyond] if beyond else [])]
    holders = await project_grant_holders(db, ids, organization_id)
    audience = holders.get(project_id, frozenset())
    members = (await db.execute(
        text(_TENANT_MEMBERS_SQL), {"org": organization_id},
    )).fetchall() if organization_id else []
    every = {str(m.email) for m in members if getattr(m, "email", None)}
    gains = sorted(audience - holders.get(beyond, frozenset())) if beyond else []
    return {
        "count": len(audience),
        "everyone": bool(every) and every <= audience,
        "sample": sorted(audience)[:AUDIENCE_SAMPLE],
        "without_access": [who for who in people if who not in audience],
        "gains": gains[:AUDIENCE_SAMPLE],
        "gains_count": len(gains),
    }


async def notify(
    db: Any,
    *,
    recipients: object,
    kind: str,
    task_id: str,
    actor_id: str,
    activity_id: str | None = None,
    excerpt: str | None = None,
) -> dict[str, list[str]]:
    """Write one notification per deliverable recipient.

    Returns ``{"notified": [...], "skipped": [...]}`` — skipped being people who
    were named but cannot see the task. The caller surfaces that rather than
    swallowing it: a mention that silently went nowhere leaves the author
    believing a colleague was pulled in.

    Does **not** commit. It is called inside the write it belongs to, so a task
    edit and the notifications it causes land together or not at all — an
    assignment that committed while its notification did not is the silent
    assignment this ticket exists to end.
    """
    if kind not in NOTIFICATION_KINDS:
        raise ValueError(f"Unknown notification kind '{kind}'.")
    wanted = notifiable(recipients, exclude=actor_id)
    if not wanted:
        return {"notified": [], "skipped": []}
    allowed = await deliverable(db, wanted, task_id)
    for who in allowed:
        row = await insert_row(db, "pm_notifications", {
            "recipient": who,
            "kind": kind,
            "task_id": task_id,
            "activity_id": activity_id,
            "actor": actor_id,
            "excerpt": excerpt,
        })
        # PUSH-ASK (task 4960): a bell row of an interrupt kind plans ONE web
        # push, in this transaction. Behind `PUSH_INTERRUPTS_ORGS`, default
        # empty: with the flag off it runs no statement. It never raises.
        if kind in _PUSHED_KINDS and row is not None:
            from gateway.reach.interrupt_push import plan_bell_push

            await plan_bell_push(db, member=who, bell_kind=kind,
                                 notification_id=getattr(row, "id", None))
    return {
        "notified": allowed,
        "skipped": [w for w in wanted if w not in set(allowed)],
    }


async def task_audience(db: Any, task_id: str) -> list[str]:
    """Who an event on this task concerns: watchers ∪ assignees (WS-27v).

    The watcher table arrived exactly as WS-27j predicted, seeded from the
    audience it replaces (migration 165 subscribes every task's author), so the
    author keeps hearing without being a special case here. Assignees stay in
    the audience in their OWN right rather than through a watcher row: holding
    the work is the claim, and unwatching must not silence an assignment.

    This is the audience, not the delivery list — ``notify`` still drops the
    actor and agents (rules 1 and 2) and filters every recipient through
    ``resolve_visibility_for`` (rule 3). A watcher who has lost the project's
    grant keeps their row and hears nothing, which is the deliberate divergence
    from Plane's membership-only check.
    """
    rows = (await db.execute(
        text(
            "SELECT watcher AS who FROM pm_task_watchers "
            "WHERE task_id = CAST(:tid AS uuid) "
            "UNION "
            "SELECT assignee AS who FROM pm_task_assignees "
            "WHERE task_id = CAST(:tid AS uuid)"
        ),
        {"tid": task_id},
    )).fetchall()
    direct = [r.who for r in rows if getattr(r, "who", None)]

    # ── WS-27bk §9.12.2(b): PLUS the watchers of the task's PROJECT CHAIN ──
    #
    # Resolved HERE, per event, rather than expanded into task watcher rows
    # when somebody subscribes. That is the whole design of migration 203: a
    # task created after the subscription is covered by it, and one click
    # never writes thousands of rows.
    #
    # A personal task has no project, and `project_chain_watchers` answers
    # empty for that rather than raising — a notification for a personal task
    # must still be delivered.
    row = (await db.execute(
        text("SELECT project_id FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
        {"tid": task_id},
    )).fetchone()
    chain = await project_chain_watchers(db, getattr(row, "project_id", None))

    # Deduped, and the union is deliberately NOT filtered here: `notify` still
    # drops the actor and agents and runs every recipient through
    # `resolve_visibility_for`. A project watcher who cannot see the task hears
    # nothing, exactly like a task watcher who lost the grant.
    seen: dict[str, None] = {}
    for who in (*direct, *chain):
        if who:
            seen.setdefault(who, None)
    return list(seen)


# ── Reading ─────────────────────────────────────────────────────────────────

#: The list. Joined to `pm_tasks` so the bell renders in one round trip, and
#: filtered by the READER's visibility — the audience was fixed when the event
#: happened, but a person who has since lost the project stops seeing the row.
#: A notification is a pointer to a task, and a pointer that outlives the
#: permission is a title leak.
_LIST_SQL = """
SELECT n.*, t.title AS task_title, t.task_number AS task_number,
       t.project_id AS project_id
  FROM pm_notifications n
  JOIN pm_tasks t ON t.id = n.task_id
 WHERE n.recipient = :me
   AND {visible}
   {unread}
 ORDER BY n.created_at DESC, n.id DESC
 LIMIT :limit OFFSET :offset
"""


@router.get("/notifications")
async def list_notifications(
    unread_only: bool = Query(False),
    page: Page = Depends(),
    user: UserContext = Depends(get_current_user),
) -> dict:
    """This caller's notifications, newest first, plus the badge count.

    There is no ``?recipient=``. The recipient is the authenticated caller and
    nothing else — a parameter would be an inbox you could read by guessing an
    address (R3).
    """
    me = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # WS-64 OP-9 (D-OP-15): scoped on the task's OWN node. A team node under
        # a personal root is visible, and its tasks carry that root as
        # ``root_project_id``, so a root scope would hide them. Both arms hold
        # every visible node at any depth, so this is the task read's own set.
        clause = vis.project_clause("t.project_id")
        sql = _LIST_SQL.format(
            visible=clause,
            unread="AND n.read_at IS NULL" if unread_only else "",
        )
        rows = (await db.execute(
            text(sql),
            {"me": me, "limit": page.limit, "offset": page.offset, **vis.params},
        )).fetchall()
        # Counted with the same visibility clause, so the badge can never
        # promise more than the list can show. WS-27v splits the count in the
        # SAME query rather than a second one: `mentions` is a subset of
        # `total` by construction here, so the two numbers can never disagree
        # about which rows they describe.
        unread = (await db.execute(
            text(
                "SELECT count(*) AS total, "
                "count(*) FILTER (WHERE n.kind = 'mention') AS mentions "
                "FROM pm_notifications n "
                "JOIN pm_tasks t ON t.id = n.task_id "
                f"WHERE n.recipient = :me AND n.read_at IS NULL AND {clause}"
            ),
            {"me": me, **vis.params},
        )).fetchone()
        wire = [_row(r) for r in rows]
        await _name_actors(db, wire)
    return {
        "rows": wire,
        "total": len(rows),
        # `{total, mentions}`, not a bare number: "you were named" is a
        # stronger claim on attention than "something you follow moved", and
        # the bell renders the two distinctly (P-20).
        "unread": {
            "total": int(getattr(unread, "total", 0) or 0),
            "mentions": int(getattr(unread, "mentions", 0) or 0),
        },
    }


async def _name_actors(db: Any, wire: list[dict]) -> None:
    """Task 1574: each row gets ``actor_name``, the directory name of its actor,
    from the one resolver (``people.core.names_of``, as the decision card does).
    An actor with no directory row (an agent, a system actor) has none, and the
    caller keeps its own label. A fault of the read leaves every name out: the
    list must never fail for a label."""
    emails = {str(r.get("actor") or "") for r in wire if "@" in str(r.get("actor") or "")}
    names: dict[str, str] = {}
    if emails:
        try:
            from gateway.routes.people.core import names_of

            # A savepoint: a failed statement must not abort the caller's
            # transaction (``tenant_session``, ``db.py`` docstring).
            async with db.begin_nested():
                names = await names_of(db, emails)
        except Exception as exc:  # noqa: BLE001 - a label never fails the list
            logging.getLogger(__name__).warning(
                "notifications.actor_names_unavailable class=%s", type(exc).__name__)
    for r in wire:
        name = names.get(str(r.get("actor") or "").strip().lower())
        # A directory name that is itself an address names nobody: the caller's
        # label (the local part) reads better.
        r["actor_name"] = None if name and "@" in name else name


async def mark_rows_read(db: Any, me: str, ids: list[str] | None) -> int:
    """The ONE write of ``read_at``: mark the unread rows of the recipient
    *me* read, in the caller's transaction. *ids* names the rows, and
    ``None`` marks every unread row of *me*. The count of rows it marked.

    Three callers: :func:`mark_read`, the member's own click, and the close of
    an agent question (AP-BUG-3, ``agent_runs._close_question_bells``). A run
    that leaves ``awaiting`` marks each recipient's bell row of its questions
    read: an answer, an outside decision (WS-55 MCP-G15), Stop, Release or
    Finish. The third is the decision on agent work, which marks each
    recipient's review bell of the task read (SW-18d,
    ``agent_review.close_review_bells``). It does not commit, and it does not move My Day. Each caller
    calls ``personal.bump_my_day`` after its commit.
    """
    if ids is None:
        sql = (
            "UPDATE pm_notifications SET read_at = now() "
            "WHERE recipient = :me AND read_at IS NULL"
        )
        params: dict[str, Any] = {"me": me}
    else:
        sql = (
            "UPDATE pm_notifications SET read_at = now() "
            "WHERE recipient = :me AND read_at IS NULL "
            "AND id = ANY(CAST(:ids AS uuid[]))"
        )
        params = {"me": me, "ids": list(ids)}
    result = await db.execute(text(sql), params)
    return int(getattr(result, "rowcount", 0) or 0)


async def mark_rows_unread(db: Any, ids: list[str]) -> list[str]:
    """The one narrow way back of :func:`mark_rows_read` (H-409 fix round 2,
    task 748). A put-back of a task reopens an agent run to ``awaiting``, so
    the bell rows of its question that the CLOSE marked read are unread
    again (``agent_runs.reopen_run_of_reopened_task``). The caller names the
    exact rows that the close itself marked, and the write touches only an
    ``agent_question`` row that is read. It does not commit. It returns the
    recipients, sorted, so the caller moves their My Day after its commit.
    """
    if not ids:
        return []
    rows = (await db.execute(text(
        "UPDATE pm_notifications SET read_at = NULL "
        "WHERE id = ANY(CAST(:ids AS uuid[])) AND kind = 'agent_question' "
        "AND read_at IS NOT NULL RETURNING recipient"), {"ids": list(ids)})).fetchall()
    return sorted({str(r.recipient) for r in rows})


@router.post("/notifications/read")
async def mark_read(
    payload: ReadIn, user: UserContext = Depends(get_current_user),
) -> dict:
    """Mark rows read. Idempotent, and scoped to the caller's own rows.

    ``read_at IS NULL`` in the WHERE is not an optimisation: without it,
    re-marking a row would move its timestamp, so "when did I first see this"
    would be rewritten by every page refresh that cleared the bell.

    An id that is not yours, or does not exist, is not an error — it is simply
    not updated. Answering 404 would turn this endpoint into an oracle for
    which notification ids exist.
    """
    me = actor(user).lower()
    if not payload.all and not payload.ids:
        return {"marked": 0}
    async with _tenant_session() as db:
        marked = await mark_rows_read(db, me, None if payload.all else list(payload.ids))
    if marked:
        # WS-58 MD-5a — after the commit: a read note leaves My Day, and
        # marking read emits no `pm.*` event (my_day_feed.md §8.4 item 5).
        from gateway.routes.projects.personal import bump_my_day

        await bump_my_day(user.organization_id, me)
    return {"marked": marked}


def _row(row: Any) -> dict:
    out = {
        field: getattr(row, field, None)
        for field in NotificationModel.model_fields
    }
    for key in ("id", "task_id", "activity_id"):
        if out.get(key) is not None:
            out[key] = str(out[key])
    return out
