"""Projects · notifications — somebody hears about it (WS-27j).

Spec: ``project-docs/specs/project_management_app.md`` §11.2 item 2.

    GET  /projects/notifications          → {rows, total, unread}
    POST /projects/notifications/read     → mark some, or all, read
    GET  /projects/notifications/prefs    → which kinds I receive (WS-27aq-1)
    PUT  /projects/notifications/prefs/kinds/{kind}          → receive it, or not
    GET  /projects/notifications/prefs/projects/{project_id} → is it muted
    PUT  /projects/notifications/prefs/projects/{project_id} → mute, or unmute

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

**A fourth rule, from WS-27aq-1: a member may silence some of it.** A row of
``pm_notification_prefs`` (migration ``pm_notification_prefs``) stops a kind
everywhere, or every silenceable kind on a project and the projects below it.
``notify()`` applies it after rule 3, so a silenced person gets no row and is
NOT in ``skipped``. ``skipped`` means "cannot see the task". Only the kinds in
:data:`SILENCEABLE_KINDS` read the table: an assignment or a mention always
arrives, because a silent assignment is the defect WS-27j closed.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, NamedTuple

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway.routes.projects.core import (
    MAX_DEPTH,
    Page,
    _tenant_session,
    actor,
    insert_row,
    load_visible_project,
    resolve_visibility,
    resolve_visibility_for,
    router,
    task_visibility_clause,
)

# `watchers` imports only from `core`, so this direction adds no cycle.
from gateway.routes.projects.watchers import project_chain_watchers, watchable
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
#: `status_changed` (WS-27aq-1, the `pm_notification_prefs` migration) tells
#: the audience of a task that it moved lane. The excerpt is `<from> → <to>`,
#: the body of the `status_change` activity. :func:`notify_status_moves` is its
#: one producer, and `PM_STATUS_NOTIFICATIONS_ENABLED` gates it.
#:
#: ⚠️ Every word table names each kind: `needs._VERB`, `feed._NOTE_WORDS`,
#: `plan._NOTE_VERBS`, the TypeScript `VERB` and the `NotificationRow.kind`
#: union. `test_projects_notifications.py` fails when one lacks a kind.
NOTIFICATION_KINDS: tuple[str, ...] = (
    "assigned", "mention", "comment", "nudge", "agent_question", "status_changed",
)

#: The kinds a member may silence (D-c). The others always arrive: an
#: `assigned` you cannot hear is the silent assignment WS-27j closed, and a
#: `mention`, a `nudge` or an `agent_question` is a person asking you for
#: something. The owner may widen this later. Widening it needs no migration.
SILENCEABLE_KINDS: tuple[str, ...] = ("comment", "status_changed")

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
#: The UI's picker inserts the address, so nobody types this by hand.
_MENTION = re.compile(r"@([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")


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

def mention_targets(body: str | None) -> list[str]:
    """Addresses @mentioned in a comment, lowercased, in first-seen order.

    Order is preserved and duplicates dropped so a comment that names somebody
    twice produces one notification, and so the *skipped* list a caller gets
    back reads in the order they wrote it.
    """
    seen: dict[str, None] = {}
    for match in _MENTION.finditer(body or ""):
        seen.setdefault(match.group(1).lower(), None)
    return list(seen)


def new_mentions(old_body: str | None, new_body: str | None) -> list[str]:
    """Only the addresses an edit ADDED, in first-seen order (WS-27v).

    Editing a comment or description must notify the *newly named* people and
    nobody twice: without this diff, fixing a typo in a comment that mentions
    three colleagues re-pings all three, and a bell that repeats itself is a
    bell people mute. Set-differenced on the folded address, the same identity
    every other mention read uses (R10).
    """
    before = set(mention_targets(old_body))
    return [who for who in mention_targets(new_body) if who not in before]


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
    # WS-27aq-1 (D-b). AFTER rule 3, and a silenced person is NOT skipped:
    # `skipped` tells the author who cannot see the task, and a member who
    # chose not to hear can see it. Writing here, and in no reader, is what
    # makes one preference quiet the two bells, My Day and Reach together.
    quiet = set(await silenced(db, allowed, task_id, kind))
    delivered = [who for who in allowed if who not in quiet]
    for who in delivered:
        await insert_row(db, "pm_notifications", {
            "recipient": who,
            "kind": kind,
            "task_id": task_id,
            "activity_id": activity_id,
            "actor": actor_id,
            "excerpt": excerpt,
        })
    return {
        "notified": delivered,
        "skipped": [w for w in wanted if w not in set(allowed)],
    }


# ── Preferences: what a member chose not to hear (WS-27aq-1) ───────────────

#: Each ``(member, task)`` pair where the member silenced ``:kind`` on the
#: task. ONE statement for any count of people and tasks, so a bulk edit of
#: 500 tasks asks once, and a single door asks with one task.
#:
#: A row matches when its project scope covers the task and its kind scope
#: covers the kind. NULL is "every". So a global opt-out (`project_id` NULL)
#: matches any task, and a project mute (`kind` NULL) matches a task whose
#: project CHAIN holds that project — the same upward walk the project
#: watchers use (D-d). A mute beats a watch, because the fan-out unions the
#: watchers first and this filter runs after.
#:
#: ⚠️ The CTE is `prefs_chain`, not `chain`. Hermetic fakes answer
#: `project_chain_watchers` by the text `WITH RECURSIVE chain`, and a shared
#: name would hand this read a list of watchers.
_SILENCED_SQL = """
WITH RECURSIVE prefs_chain AS (
    SELECT t.id AS task_id, p.id, p.parent_project_id, 1 AS depth
      FROM pm_tasks t
      JOIN pm_projects p ON p.id = t.project_id
     WHERE t.id = ANY(CAST(:tids AS uuid[]))
    UNION ALL
    SELECT c.task_id, p.id, p.parent_project_id, c.depth + 1
      FROM pm_projects p
      JOIN prefs_chain c ON p.id = c.parent_project_id
     WHERE c.depth < :max_depth
)
SELECT DISTINCT np.member_email, t.id::text AS task_id
  FROM pm_notification_prefs np
  JOIN pm_tasks t ON t.id = ANY(CAST(:tids AS uuid[]))
 WHERE np.member_email = ANY(CAST(:who AS text[]))
   AND (np.kind IS NULL OR np.kind = :kind)
   AND (np.project_id IS NULL
        OR np.project_id IN (
            SELECT c.id FROM prefs_chain c WHERE c.task_id = t.id))
"""


async def silenced_pairs(
    db: Any, recipients: list[str], task_ids: list[str], kind: str,
) -> set[tuple[str, str]]:
    """The ``(member, task_id)`` pairs where the member silenced ``kind``.

    Asks nothing for a kind outside :data:`SILENCEABLE_KINDS`, so an
    assignment or a mention costs no extra query and can never be silenced,
    whatever rows the table holds.
    """
    if kind not in SILENCEABLE_KINDS or not recipients or not task_ids:
        return set()
    rows = (await db.execute(
        text(_SILENCED_SQL),
        {"tids": list(task_ids), "who": list(recipients), "kind": kind,
         "max_depth": MAX_DEPTH},
    )).fetchall()
    return {
        (str(r.member_email), str(r.task_id)) for r in rows
        if getattr(r, "member_email", None) and getattr(r, "task_id", None)
    }


async def silenced(
    db: Any, recipients: list[str], task_id: str, kind: str,
) -> list[str]:
    """Of these people, the ones who silenced ``kind`` on this task (D-b).

    The one-task face of :func:`silenced_pairs`, so the rule has one SQL.
    """
    pairs = await silenced_pairs(db, recipients, [task_id], kind)
    return sorted({who for who, _ in pairs})


# ── The status move (WS-27aq-1, D-e) ────────────────────────────────────────

def status_notifications_enabled() -> bool:
    """The flag ``PM_STATUS_NOTIFICATIONS_ENABLED`` (default OFF, D-g).

    Its one reader. With it off, no door writes a ``status_changed`` row.
    The preferences do not read it: a mute applies with the flag on or off.
    """
    from acb_common import get_settings

    return bool(get_settings().pm_status_notifications_enabled)


def status_excerpt(before: object, after: object) -> str:
    """``<from> → <to>``, the body of the ``status_change`` activity (D-f)."""
    return f"{before} → {after}"


def task_key(task_id: object) -> str:
    """A task id as Postgres prints it: lower case, with hyphens.

    ⚠️ Every dict this module keys by task id is keyed by THIS. Postgres
    accepts `9F1C…`, `{9f1c…}` and `9f1c…` with no hyphens as one uuid, and
    answers each as the canonical text. A caller's raw path string read back
    against that text misses, and an empty audience writes no row and raises
    no error (fix round 2). A string that is no uuid stays as it is: the
    query then refuses it, as `CAST(:tid AS uuid)` always did.
    """
    raw = str(task_id or "").strip()
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return raw


class StatusMove(NamedTuple):
    """One lane move of one task. The ids decide whether it moved at all."""

    task_id: str
    from_id: str
    to_id: str
    from_name: str
    to_name: str


def status_move(task_id: object, moved: dict[str, Any]) -> StatusMove:
    """The move that ``core.apply_status_transition`` reports, as a
    :class:`StatusMove`. Every single-task door builds its move here.

    A lane with no id reads as an empty id, and the producer never drops a
    move for an empty id. A real lane row always has one.
    """
    def lane_id(row: Any) -> str:
        return str(getattr(row, "id", "") or "")

    return StatusMove(
        str(task_id), lane_id(moved["from"]), lane_id(moved["to"]),
        str(moved["from"].name), str(moved["to"].name),
    )


async def visible_tasks(
    db: Any, who: str, task_ids: list[str], *, cache: dict[str, Any],
) -> set[str]:
    """Of these tasks, the ones ``who`` can open (rule 3), in ONE statement.

    The same ``task_visibility_clause`` that :func:`deliverable` uses, so a
    batch and a single door cannot disagree about who may see a task.
    """
    if who not in cache:
        cache[who] = await resolve_visibility_for(db, who)
    vis = cache[who]
    rows = (await db.execute(
        text(
            "SELECT t.id::text AS id FROM pm_tasks t "
            "WHERE t.id = ANY(CAST(:tids AS uuid[])) "
            f"AND {task_visibility_clause(vis)}"
        ),
        {"tids": list(task_ids), **vis.params},
    )).fetchall()
    return {str(r.id) for r in rows if getattr(r, "id", None)}


async def notify_status_moves(
    db: Any, moves: list[StatusMove], *, actor_id: str,
) -> list[str]:
    """Ring the audience of each task that moved lane. Returns who heard.

    THE one producer of ``status_changed``, called by every notifying door
    inside its own transaction (D-e). A bus listener is wrong for the reason
    the module docstring gives: ``emit`` swallows a failure.

    * A move into the lane the task already holds is no move, and rings
      nobody. ``apply_status_transition`` does not refuse one: "Mark done"
      on a done task moves Done to Done.
    * One move: one row for each member of :func:`task_audience` who may hear
      it (rules 1 to 4, through :func:`notify`).
    * Many moves (a bulk edit): ONE row for each person, on the first task
      they may hear about, and the excerpt names the count of the others.
      "Ring once and say fifty", the rule `bulk.py` applies to assignment.
      The reads are batched: one audience read, one preference read, and a
      visibility read for each PERSON, never one for each task.

    The doors that never call it — a cascade child, a workflow automation and
    the lifecycle sweep — are named in the structural fence of
    ``tests/unit/test_projects_notifications.py``.
    """
    moves = [
        m._replace(task_id=task_key(m.task_id)) for m in moves
        if not (m.from_id and m.from_id == m.to_id)
    ]
    if not moves or not status_notifications_enabled():
        return []
    if len(moves) == 1:
        move = moves[0]
        sent = await notify(
            db, recipients=await task_audience(db, move.task_id),
            kind="status_changed", task_id=move.task_id, actor_id=actor_id,
            excerpt=excerpt_of(status_excerpt(move.from_name, move.to_name)),
        )
        return list(sent["notified"])

    # Who may hear about which task, in the order of the batch. The same
    # filters `notify` applies, so the task each person is told about is one
    # they can open and did not silence.
    task_ids = list(dict.fromkeys(m.task_id for m in moves))
    audiences = await task_audiences(db, task_ids)
    wanted = {
        tid: notifiable(audiences.get(tid, []), exclude=actor_id) for tid in task_ids
    }
    people = sorted({who for names in wanted.values() for who in names})
    if not people:
        return []
    cache: dict[str, Any] = {}
    can_open = {who: await visible_tasks(db, who, task_ids, cache=cache) for who in people}
    quiet = await silenced_pairs(db, people, task_ids, "status_changed")

    per_person: dict[str, list[tuple[str, str]]] = {}
    for move in moves:
        for who in wanted.get(move.task_id, []):
            if move.task_id in can_open[who] and (who, move.task_id) not in quiet:
                per_person.setdefault(who, []).append(
                    (move.task_id, status_excerpt(move.from_name, move.to_name)),
                )

    heard: list[str] = []
    for who, items in sorted(per_person.items()):
        task_id, words = items[0]
        others = len(items) - 1
        sent = await notify(
            db, recipients=[who], kind="status_changed", task_id=task_id,
            actor_id=actor_id,
            excerpt=excerpt_of(
                f"{words}, and {others} other task(s)" if others else words,
            ),
        )
        heard.extend(sent["notified"])
    return heard


async def task_audiences(db: Any, task_ids: list[str]) -> dict[str, list[str]]:
    """Who an event on each task concerns: its watchers, its assignees and
    the watchers of its project chain (WS-27v, WS-27bk). THE one audience read.

    One task or five hundred: the direct audience is ONE statement for the
    whole set, the projects are one more, and the chain is one walk for each
    DISTINCT project. A bulk edit of 500 tasks in two projects asks four
    times, not a thousand (WS-27aq-1, fix round 1). :func:`task_audience`
    is the one-task face of this function, so the two cannot disagree.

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
    asked = [str(t) for t in task_ids if t]
    ids = list(dict.fromkeys(task_key(t) for t in asked))
    if not ids:
        return {}
    rows = (await db.execute(
        text(
            "SELECT task_id, watcher AS who FROM pm_task_watchers "
            "WHERE task_id = ANY(CAST(:tids AS uuid[])) "
            "UNION "
            "SELECT task_id, assignee AS who FROM pm_task_assignees "
            "WHERE task_id = ANY(CAST(:tids AS uuid[]))"
        ),
        {"tids": ids},
    )).fetchall()
    direct: dict[str, list[str]] = {}
    for r in rows:
        # A row that names no task is attributed to NO task, never guessed.
        if getattr(r, "who", None) and getattr(r, "task_id", None):
            direct.setdefault(task_key(r.task_id), []).append(r.who)

    # ── WS-27bk §9.12.2(b): PLUS the watchers of each task's PROJECT CHAIN ──
    #
    # Resolved HERE, per event, rather than expanded into task watcher rows
    # when somebody subscribes. That is the whole design of migration 203: a
    # task created after the subscription is covered by it, and one click
    # never writes thousands of rows.
    #
    # A personal task has no project, and `project_chain_watchers` answers
    # empty for that rather than raising — a notification for a personal task
    # must still be delivered.
    homes = (await db.execute(
        text(
            "SELECT id, project_id FROM pm_tasks "
            "WHERE id = ANY(CAST(:tids AS uuid[]))"
        ),
        {"tids": ids},
    )).fetchall()
    project_of = {
        task_key(r.id): getattr(r, "project_id", None)
        for r in homes if getattr(r, "id", None)
    }
    chains: dict[str, list[str]] = {}
    for pid in dict.fromkeys(str(p) for p in project_of.values() if p):
        chains[pid] = await project_chain_watchers(db, pid)

    # Deduped, and the union is deliberately NOT filtered here: `notify` still
    # drops the actor and agents and runs every recipient through
    # `resolve_visibility_for`. A project watcher who cannot see the task hears
    # nothing, exactly like a task watcher who lost the grant.
    by_key: dict[str, list[str]] = {}
    for tid in ids:
        pid = project_of.get(tid)
        chain = chains.get(str(pid), []) if pid else []
        seen: dict[str, None] = {}
        for who in (*direct.get(tid, []), *chain):
            if who:
                seen.setdefault(who, None)
        by_key[tid] = list(seen)
    # Each id the caller passed reads back its own audience, whatever its
    # spelling, and so does the canonical key.
    out = dict(by_key)
    for raw in asked:
        out[raw] = by_key.get(task_key(raw), [])
    return out


async def task_audience(db: Any, task_id: str) -> list[str]:
    """The audience of ONE task: :func:`task_audiences` for a set of one."""
    return (await task_audiences(db, [task_id])).get(str(task_id), [])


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
        clause = vis.project_clause("t.root_project_id")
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
    return {
        "rows": [_row(r) for r in rows],
        "total": len(rows),
        # `{total, mentions}`, not a bare number: "you were named" is a
        # stronger claim on attention than "something you follow moved", and
        # the bell renders the two distinctly (P-20).
        "unread": {
            "total": int(getattr(unread, "total", 0) or 0),
            "mentions": int(getattr(unread, "mentions", 0) or 0),
        },
    }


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
        if payload.all:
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
            params = {"me": me, "ids": list(payload.ids)}
        result = await db.execute(text(sql), params)
    marked = int(getattr(result, "rowcount", 0) or 0)
    if marked:
        # WS-58 MD-5a — after the commit: a read note leaves My Day, and
        # marking read emits no `pm.*` event (my_day_feed.md §8.4 item 5).
        from gateway.routes.projects.personal import bump_my_day

        await bump_my_day(user.organization_id, me)
    return {"marked": marked}


# ── The preference routes (WS-27aq-1, D-h and D-i) ─────────────────────────
#
# ⚠️ **The member is the session's, never a parameter (R5, D-i).** No route
# here takes an address, so there is no request shape that reads or writes
# somebody else's preferences. Every statement filters on the caller's own
# `member_email`, and RLS bounds it to the caller's organization.

class KindPrefIn(BaseModel):
    """Receive this kind (``true``), or not (``false``)."""
    enabled: bool


class ProjectMuteIn(BaseModel):
    """Mute this project and every project below it (``true``), or not."""
    muted: bool


def _member(user: UserContext) -> str:
    """The caller as a preference row stores them, or 422.

    The row's CHECKs refuse an agent and a mixed-case address. A refusal
    here is a clear 422 rather than an IntegrityError that reads as a 500.
    """
    clean = watchable([actor(user)])
    if not clean:
        raise HTTPException(
            status_code=422,
            detail="Only a member with an address has notification settings.",
        )
    return clean[0]


def _silenceable_kind(kind: str) -> str:
    """A kind a member may silence, or 422 (D-a, D-c)."""
    clean = (kind or "").strip().lower()
    if clean not in NOTIFICATION_KINDS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown notification kind '{kind}'. One of: "
                f"{list(NOTIFICATION_KINDS)}."
            ),
        )
    if clean not in SILENCEABLE_KINDS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"'{clean}' always arrives. You can turn off only: "
                f"{list(SILENCEABLE_KINDS)}."
            ),
        )
    return clean


def _project_key(project_id: str) -> str:
    """A project id, or 404. A malformed id is a project that does not
    exist, and the cast in the query would otherwise answer 500."""
    import uuid

    try:
        return str(uuid.UUID(str(project_id)))
    except ValueError:
        raise HTTPException(status_code=404, detail="Project not found") from None


#: The mutes of the caller that cover ``:pid``: on it, or on an ancestor.
_MUTES_SQL = """
WITH RECURSIVE prefs_chain AS (
    SELECT id, parent_project_id, 1 AS depth
      FROM pm_projects
     WHERE id = CAST(:pid AS uuid)
    UNION ALL
    SELECT p.id, p.parent_project_id, c.depth + 1
      FROM pm_projects p
      JOIN prefs_chain c ON p.id = c.parent_project_id
     WHERE c.depth < :max_depth
)
SELECT np.project_id
  FROM pm_notification_prefs np
 WHERE np.member_email = :me
   AND np.kind IS NULL
   AND np.project_id IN (SELECT id FROM prefs_chain)
"""


@router.get("/notifications/prefs")
async def get_notification_prefs(
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Which kinds the caller receives, everywhere.

    ``kinds`` names each kind a member may turn off, with ``true`` when it
    arrives. ``always`` names the kinds that always arrive, so a surface can
    say so rather than draw a switch that does nothing.
    """
    me = _member(user)
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                "SELECT kind FROM pm_notification_prefs "
                "WHERE member_email = :me AND project_id IS NULL "
                "AND kind IS NOT NULL"
            ),
            {"me": me},
        )).fetchall()
    off = {str(r.kind) for r in rows if getattr(r, "kind", None)}
    return {
        "kinds": {kind: kind not in off for kind in SILENCEABLE_KINDS},
        "always": [k for k in NOTIFICATION_KINDS if k not in SILENCEABLE_KINDS],
    }


@router.put("/notifications/prefs/kinds/{kind}")
async def set_kind_pref(
    kind: str, payload: KindPrefIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Turn one kind on or off, everywhere. Idempotent both ways.

    Off writes the global row (``project_id`` NULL). The unique key is
    NULLS NOT DISTINCT, so a second off is a conflict and writes nothing.
    """
    clean = _silenceable_kind(kind)
    me = _member(user)
    async with _tenant_session() as db:
        if payload.enabled:
            await db.execute(
                text(
                    "DELETE FROM pm_notification_prefs "
                    "WHERE member_email = :me AND project_id IS NULL "
                    "AND kind = :kind"
                ),
                {"me": me, "kind": clean},
            )
        else:
            await db.execute(
                text(
                    "INSERT INTO pm_notification_prefs "
                    "  (member_email, project_id, kind) "
                    "VALUES (:me, NULL, :kind) "
                    "ON CONFLICT ON CONSTRAINT pm_notification_prefs_one "
                    "DO NOTHING"
                ),
                {"me": me, "kind": clean},
            )
    return {"kind": clean, "enabled": payload.enabled}


@router.get("/notifications/prefs/projects/{project_id}")
async def get_project_mute(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Whether the caller muted this project, and whether a parent does.

    ``inherited`` is what stops the toggle from lying, as it does for a
    project watch: a mute on a parent already silences this project, and a
    control that read "not muted" would invite a second mute that changes
    nothing.
    """
    pid = _project_key(project_id)
    me = _member(user)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # R5: an invisible project is 404, never 403.
        await load_visible_project(db, vis, pid)
        rows = (await db.execute(
            text(_MUTES_SQL),
            {"pid": pid, "me": me, "max_depth": MAX_DEPTH},
        )).fetchall()
    covering = {str(r.project_id) for r in rows if getattr(r, "project_id", None)}
    return {
        "project_id": pid,
        "muted": pid in covering,
        "inherited": bool(covering - {pid}),
    }


@router.put("/notifications/prefs/projects/{project_id}")
async def set_project_mute(
    project_id: str, payload: ProjectMuteIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Mute or unmute one project for the caller. Idempotent both ways.

    A mute silences every kind in :data:`SILENCEABLE_KINDS` on each task
    whose project chain holds this project (D-d). It never silences an
    assignment or a mention (D-c). An unmute does not bring back the rows
    that the mute stopped (D-b).
    """
    pid = _project_key(project_id)
    me = _member(user)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_project(db, vis, pid)
        if payload.muted:
            await db.execute(
                text(
                    "INSERT INTO pm_notification_prefs "
                    "  (member_email, project_id, kind) "
                    "VALUES (:me, CAST(:pid AS uuid), NULL) "
                    "ON CONFLICT ON CONSTRAINT pm_notification_prefs_one "
                    "DO NOTHING"
                ),
                {"me": me, "pid": pid},
            )
        else:
            await db.execute(
                text(
                    "DELETE FROM pm_notification_prefs "
                    "WHERE member_email = :me "
                    "AND project_id = CAST(:pid AS uuid) AND kind IS NULL"
                ),
                {"me": me, "pid": pid},
            )
    return {"project_id": pid, "muted": payload.muted}


def _row(row: Any) -> dict:
    out = {
        field: getattr(row, field, None)
        for field in NotificationModel.model_fields
    }
    for key in ("id", "task_id", "activity_id"):
        if out.get(key) is not None:
            out[key] = str(out[key])
    return out
