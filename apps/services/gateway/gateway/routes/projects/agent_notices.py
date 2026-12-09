"""The notice channel: a steer or a pause to a running agent (WS-MCP SW-64).

Spec: ``project-docs/specs/agent_coordination.md`` §3.11.1 "The notice
channel", §5.11 SW-64, §3.12.7 rule 8 and Q22 of §8.2. Task 5462.

    POST /projects/agent-runs/{run_id}/notices   a steer or a pause, by a person

This module is the ONE writer of ``pm_agent_run_notices`` (migration
``655_pm_agent_run_notices.sql``, FORCE RLS). It also holds the delivery:
:func:`notices_for` reads the unread notices of the caller's own runs for the
five answers that an agent reads, and :func:`mark_read` reads the thought that
names a notice.

The rules:

* :func:`filters.agent_notices_allowed` is the one reader of
  ``AGENT_NOTICES_ORGS``. Off, the route answers 404 before any read, and no
  answer carries ``notices`` or ``unread_notices``.
* Each route takes its session from ``_tenant_session()``, so the tenant and
  the sender are those of the session, never of the request (R5).
* The order of the checks: the visibility of the run (404 for "no such run"
  and "not yours", so the route never shows that a run exists), the replay,
  the authority (403), the status and the child run (409), and the cap (429).
  A replay comes before the 409 and the cap, as the activity route does, and
  it still passes the visibility and the authority.
* Who may steer (:func:`person_may_steer_sql` and :func:`may_steer`): the
  run's member, the app lead of the task (``authority.LED_SUBTREE_SQL``, only
  with ``APP_LEAD_RUNS_ORGS`` on), and an owner or admin who can see the run
  (Q22). A manager, an assignee alone, a holder of
  ``RELEASE_ADMIN_PERMISSION`` alone and any signed agent get 403. An agent
  writes to another agent through SW-65.
* A pause is a steer with fixed words (:data:`PAUSE_WORDS`). No new run state.
* Delivery goes only to the run's OWN agent: the same member, the same client
  stamp, the same connection and the same MCP session (SW-7). A person never
  receives a notice.

SW-64b (task 5620, §5.11) adds two reads of the table, and no write.
:func:`steer_unread_of` gives a run read and a map node the key
``steer_unread`` (the line "Steer not read"). :func:`unread_bell_sql` and
:func:`unread_bell_still_sql` give step 6 of the sweep the notices that get
ONE bell to their sender. :func:`steer_unread_sql` is the one rule of both.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common.db import current_tenant
from fastapi import Depends, HTTPException, Response
from gateway.routes.projects.agent_runs import (
    _ENABLED,
    _agent_connection,
    _agent_session,
    _agent_via,
    _clock,
    _load_visible_run,
    _lock_run,
    _member,
    _parse_uuid,
    _refusal,
    lead_runs_param,
    steer_target,
)
from gateway.routes.projects.authority import LED_SUBTREE_SQL
from gateway.routes.projects.core import _tenant_session, router, wire
from gateway.routes.projects.filters import agent_notices_allowed
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The kinds of the table (migration 655). SW-64 writes the first two.
NOTICE_KINDS: tuple[str, ...] = ("steer", "pause", "watch", "request", "task_changed")
#: The kinds that a person posts through the route.
POST_KINDS: tuple[str, ...] = ("steer", "pause")
#: The most characters of a stored body (the CHECK of migration 655).
NOTICE_BODY_MAX = 1000
#: The fixed words of a pause. The server adds them, so an agent always reads
#: the same instruction.
PAUSE_WORDS = "Post waiting on member, then stop."
#: The most characters that a person sends with a pause: the words of the
#: server and one space must still fit.
PAUSE_TEXT_MAX = NOTICE_BODY_MAX - len(PAUSE_WORDS) - 1
#: The cap: at most 10 notices for each run in a rolling 60 minutes, from all
#: senders and of all kinds, counted under the lock of the run.
NOTICE_CAP = 10
NOTICE_WINDOW_S = 3600
#: The most notices on one answer, oldest first.
NOTICES_MAX = 3
#: The run statuses that take a notice. A run that stops or ended gets 409.
NOTICE_STATUSES: frozenset[str] = frozenset({"created", "in_progress", "awaiting"})
#: Q22. The organization roles that may steer any run that they can see. A
#: role from the session, never a permission: ``admin:members:manage`` alone
#: does not steer, and neither does the role manager.
STEER_ROLES: frozenset[str] = frozenset({"owner", "admin"})

#: The keys of an answer that carry the notices.
NOTICES_KEY = "notices"
UNREAD_KEY = "unread_notices"

#: The codes of the refusals.
NOTICE_REFUSED = "notice_refused"
NOTICE_REFUSAL = (
    "Only the member of this run, the app lead of its task, or an owner or admin"
    " can steer this agent."
)
NOTICE_AGENT_REFUSAL = (
    "An agent connection cannot steer a run. A person steers a run."
)
NOTICE_RUN_ENDED = "notice_run_ended"
NOTICE_RUN_ENDED_TEXT = "This run is not running, so it takes no steer."
NOTICE_CHILD_RUN = "notice_child_run"
NOTICE_CHILD_RUN_TEXT = (
    "This run is a sub-agent of another run, and it takes no steer. Steer its"
    " parent run."
)
NOTICE_CAP_CODE = "notice_cap"
NOTICE_CAP_TEXT = (
    f"This run got {NOTICE_CAP} notices in the last hour. Wait, then send again."
)
NOTICE_KEY_REUSED = "notice_key_reused"
NOTICE_KEY_REUSED_TEXT = (
    "Another person used this idempotency key on this run. Send a new key."
)

#: A notice id in the text of a thought, in any case.
_UUID_IN_TEXT = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
#: The most ids that one thought marks read. A thought is short text.
_MARK_MAX = 50


def person_may_steer_sql(run: str) -> str:
    """Who may steer, for a PERSON, in SQL over the run alias *run* (SW-64):
    the run's member, or a lead of the project of the run's task, or of any
    ancestor project. It binds ``:me``, the caller's address in lower case,
    and ``:lead_runs`` (:func:`agent_runs.lead_runs_param`).

    Not :func:`agent_runs.person_may_end_sql`: that text admits an assignee,
    and an assignee may not direct the member's agent (a confused deputy). The
    walk is ``authority.LED_SUBTREE_SQL``, embedded and not copied. The role
    half (Q22) is :func:`holds_steer_role`, from the session.
    """
    return (
        f"(lower({run}.member_email) = :me"
        f" OR (CAST(:lead_runs AS boolean) AND EXISTS (SELECT 1 FROM pm_tasks lt"
        f" WHERE lt.id = {run}.task_id AND lt.project_id IN ({LED_SUBTREE_SQL}))))"
    )


def holds_steer_role(user: UserContext) -> bool:
    """Q22. True for a PERSON with a role of :data:`STEER_ROLES`, from the
    session. A signed agent holds no role here."""
    if getattr(user, "agent", None) is not None:
        return False
    return bool(user.roles & STEER_ROLES)


async def may_steer(db: Any, run: Any, user: UserContext) -> bool:
    """True when *user* may send a notice to *run*, a task run that *user*
    can see. A signed agent never may (SW-65 owns the notices of agents)."""
    if getattr(user, "agent", None) is not None:
        return False
    if holds_steer_role(user):
        return True
    held = (await db.execute(
        text(f"SELECT {person_may_steer_sql('r')} FROM pm_agent_runs r"
             " WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"),
        {"rid": str(run.id), "me": _member(user), "lead_runs": lead_runs_param(user)},
    )).scalar()
    return bool(held)


class NoticeIn(BaseModel):
    """The body of a notice. The sender, the tenant and the run come from the
    session and the path, never from the body (R5)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["steer", "pause"]
    body: str | None = Field(None, max_length=NOTICE_BODY_MAX)
    idempotency_key: str = Field(..., min_length=1, max_length=200)


def notice_body(payload: NoticeIn) -> str:
    """The stored text: the steer, or the pause with :data:`PAUSE_WORDS`.
    A steer with no text, and a pause text that leaves no room for the
    words, get 422."""
    said = (payload.body or "").replace("\x00", "").strip()
    if payload.kind == "steer":
        if not said:
            raise HTTPException(status_code=422, detail="A steer needs a body.")
        return said
    if len(said) > PAUSE_TEXT_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"The text of a pause holds at most {PAUSE_TEXT_MAX} characters.")
    return f"{said} {PAUSE_WORDS}" if said else PAUSE_WORDS


_REPLAY_SQL = (
    "SELECT * FROM pm_agent_run_notices"
    " WHERE run_id = CAST(:rid AS uuid) AND idempotency_key = :key"
)
_RECENT_SQL = (
    "SELECT count(*) FROM pm_agent_run_notices"
    " WHERE run_id = CAST(:rid AS uuid)"
    "   AND created_at > CAST(:now AS timestamptz) - make_interval(secs => :window)"
)
_INSERT_SQL = (
    "INSERT INTO pm_agent_run_notices"
    " (run_id, kind, body, sender_email, idempotency_key, created_at)"
    " VALUES (CAST(:rid AS uuid), :kind, :body, :me, :key, CAST(:now AS timestamptz))"
    " RETURNING *"
)


def notice_out(row: Any, sender_name: str | None = None) -> dict[str, Any]:
    """The wire of one notice. ``sender_name`` is the display name of the
    sender at read time, or the address when the member has none."""
    sender = getattr(row, "sender_email", None)
    return {
        "id": str(row.id),
        "run_id": str(row.run_id),
        "kind": row.kind,
        "body": row.body,
        "sender_email": sender,
        "sender_name": sender_name or sender,
        "sender_run_id": wire(getattr(row, "sender_run_id", None)),
        "created_at": wire(row.created_at),
    }


async def _steer_target(db: Any, user: UserContext, run_id: str) -> tuple[Any, str | None]:
    """The task run that the caller steers, and the parent id when *run_id*
    is a child run (:func:`agent_runs.steer_target`, the one module that
    names the child columns). A run that the caller cannot see is 404, also a
    child under such a run."""
    found, parent = await steer_target(db, run_id)
    if not found:
        raise HTTPException(status_code=404, detail="Agent run not found")
    steered = parent or run_id
    await _load_visible_run(db, user, steered)
    return await _lock_run(db, steered), parent


@router.post("/agent-runs/{run_id}/notices", status_code=201, dependencies=_ENABLED)
async def post_agent_notice(
    run_id: str, payload: NoticeIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Send one steer or pause to a running agent (SW-64).

    201 with the new notice. 200 with the notice that already holds this
    ``idempotency_key``, and that replay writes nothing and counts nothing.
    404 with the flag off, for a run that the caller cannot see, and for no
    such run. 403 for a caller who may not steer. 409 for a run that is not
    running, and for a child run (the code names its parent). 429 for the
    eleventh notice of a run in one hour.
    """
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    run_id = _parse_uuid(run_id, "Agent run")
    body = notice_body(payload)
    me = _member(user)
    async with _tenant_session() as db:
        run, parent = await _steer_target(db, user, run_id)
        old = (None if parent is not None else (await db.execute(
            text(_REPLAY_SQL), {"rid": run_id, "key": payload.idempotency_key},
        )).fetchone())
        if not await may_steer(db, run, user):
            agent = getattr(user, "agent", None) is not None
            raise _refusal(403, NOTICE_REFUSED,
                           NOTICE_AGENT_REFUSAL if agent else NOTICE_REFUSAL)
        if old is not None:
            if str(old.sender_email or "") != me:
                raise _refusal(409, NOTICE_KEY_REUSED, NOTICE_KEY_REUSED_TEXT)
            response.status_code = 200
            return {"notice": notice_out(old), "created": False}
        if parent is not None:
            raise HTTPException(status_code=409, detail={
                "error": NOTICE_CHILD_RUN, "message": NOTICE_CHILD_RUN_TEXT,
                "parent_id": parent})
        if run.status not in NOTICE_STATUSES:
            raise _refusal(409, NOTICE_RUN_ENDED, NOTICE_RUN_ENDED_TEXT)
        now = await _clock(db)
        recent = int((await db.execute(text(_RECENT_SQL), {
            "rid": run_id, "now": now, "window": NOTICE_WINDOW_S})).scalar() or 0)
        if recent >= NOTICE_CAP:
            raise _refusal(429, NOTICE_CAP_CODE, NOTICE_CAP_TEXT)
        row = (await db.execute(text(_INSERT_SQL), {
            "rid": run_id, "kind": payload.kind, "body": body, "me": me,
            "key": payload.idempotency_key, "now": now,
        })).fetchone()
    return {"notice": notice_out(row), "created": True}


# ── Delivery (SW-64, §3.11.1 "Delivery") ────────────────────────────────────


def own_agent(run: Any, user: UserContext) -> bool:
    """True when *user* is the run's OWN agent: a signed agent of the same
    member, the same client stamp and the same connection (SW-13b), in the
    MCP session of the run (SW-7). A run with no session key belongs to each
    session of its connection, as the claim reads it. A person is never the
    agent of a run. An agent with a malformed client stamp is False, never a
    403, so a GET of runs keeps its status with the flag on."""
    if getattr(user, "agent", None) is None:
        return False
    try:
        via = _agent_via(user)
    except HTTPException:
        # A malformed client stamp owns no run. A read gives no notice and
        # keeps its status: only the write routes refuse with 403.
        return False
    if str(getattr(run, "member_email", "") or "").strip().lower() != _member(user):
        return False
    if getattr(run, "client_via", None) != via:
        return False
    connection = getattr(run, "connection_id", None)
    if connection is None or str(connection).lower() != str(_agent_connection(user)).lower():
        return False
    key = getattr(run, "session_key", None)
    return key is None or key == _agent_session(user)


#: The unread notices of a list of runs: at most :data:`NOTICES_MAX` for each
#: run, oldest first, with the count of all unread notices of the run. The
#: name of a sender comes from app_user at read time, in the same org.
_UNREAD_SQL = (
    "SELECT n.*, coalesce(u.display_name, n.sender_email) AS sender_name"
    "  FROM (SELECT x.*,"
    "          row_number() OVER (PARTITION BY x.run_id ORDER BY x.created_at, x.id) AS rn,"
    "          count(*) OVER (PARTITION BY x.run_id) AS unread"
    "          FROM pm_agent_run_notices x"
    "         WHERE x.run_id = ANY(CAST(:ids AS uuid[])) AND x.read_at IS NULL) n"
    "  LEFT JOIN LATERAL (SELECT a.display_name FROM app_user a"
    "                      WHERE lower(a.email) = n.sender_email"
    "                        AND a.organization_id = n.organization_id"
    "                      LIMIT 1) u ON true"
    f" WHERE n.rn <= {NOTICES_MAX}"
    " ORDER BY n.run_id, n.created_at, n.id"
)
#: The first delivery of each notice that an answer holds.
_DELIVERED_SQL = (
    "UPDATE pm_agent_run_notices SET delivered_at = clock_timestamp()"
    " WHERE id = ANY(CAST(:ids AS uuid[])) AND delivered_at IS NULL"
)


async def notices_for(db: Any, user: UserContext,
                      runs: list[Any]) -> dict[str, tuple[list[dict[str, Any]], int]] | None:
    """The unread notices of each run of *runs* whose OWN agent *user* is,
    by run id: ``(notices, unread)``. ``None`` while the flag is off for the
    org of the session, so the caller adds no key and the wire is unchanged.

    One read for the list. A second write stamps ``delivered_at`` only when
    the answer holds a notice that no answer held before. The row of a
    notice stays unread, so it rides each answer until a thought reads it."""
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        return None
    mine = [str(r.id) for r in runs if own_agent(r, user)]
    if not mine:
        return {}
    out: dict[str, tuple[list[dict[str, Any]], int]] = {i: ([], 0) for i in mine}
    rows = (await db.execute(text(_UNREAD_SQL), {"ids": mine})).fetchall()
    fresh: list[str] = []
    for row in rows:
        key = str(row.run_id)
        shown, _ = out[key]
        shown.append(notice_out(row, row.sender_name))
        out[key] = (shown, int(row.unread))
        if row.delivered_at is None:
            fresh.append(str(row.id))
    if fresh:
        await db.execute(text(_DELIVERED_SQL), {"ids": fresh})
    return out


async def notices_of_run(db: Any, user: UserContext, run: Any) -> list[dict[str, Any]] | None:
    """The notices of one run for an answer, or ``None``: the answer then has
    no key. ``[]`` when the flag is on and the run is the caller's own with
    no unread notice."""
    found = await notices_for(db, user, [run])
    if found is None or str(run.id) not in found:
        return None
    return found[str(run.id)][0]


#: The columns of a run that :func:`own_agent` reads, for an answer that holds
#: only the id of the run (the claim).
_OWNER_SQL = (
    "SELECT r.id, r.member_email, r.client_via, r.connection_id, r.session_key"
    "  FROM pm_agent_runs r WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"
)


async def notices_of_run_id(db: Any, user: UserContext,
                            run_id: str) -> list[dict[str, Any]] | None:
    """:func:`notices_of_run` for a run that the answer names by id only.
    No read while the flag is off."""
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        return None
    run = (await db.execute(text(_OWNER_SQL), {"rid": run_id})).fetchone()
    return None if run is None else await notices_of_run(db, user, run)


_MARK_SQL = (
    "UPDATE pm_agent_run_notices"
    "   SET read_at = clock_timestamp(), delivered_at = coalesce(delivered_at, clock_timestamp())"
    " WHERE run_id = CAST(:rid AS uuid) AND read_at IS NULL"
    "   AND id = ANY(CAST(:ids AS uuid[]))"
)


async def mark_read(db: Any, run: Any, user: UserContext, kind: str, body: str | None) -> None:
    """A thought of the run's OWN agent that holds the full id of a notice,
    in any case, reads it (§3.11.1 "Reading"). Only the notices of that run.
    In the transaction of the thought, before the answer reads the notices,
    so a read notice does not ride the answer of the thought itself."""
    if kind != "thought" or not body:
        return
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        return
    if not own_agent(run, user):
        return
    ids = list(dict.fromkeys(m.lower() for m in _UUID_IN_TEXT.findall(body)))[:_MARK_MAX]
    if ids:
        await db.execute(text(_MARK_SQL), {"rid": str(run.id), "ids": ids})


# ── "Steer not read" and one bell to the sender (SW-64b, task 5620) ─────────
#
# A derived field and one bell. No table, no column and no loop: the line is a
# read of this table, and the bell is step 6 of the SW-10a sweep tick
# (``gateway/agent_run_sweep.py``). This module keeps the SQL of the table.

#: SW-64b. The kinds that count: the ones that a person sends. ``watch``,
#: ``request`` and ``task_changed`` never count, and a row with no
#: ``sender_email`` (a run sender) never counts.
STEER_UNREAD_KINDS: tuple[str, ...] = POST_KINDS
#: SW-64b. The age in seconds of an unread steer before the line shows and the
#: bell goes, by the clock of the database.
STEER_UNREAD_AFTER_S = 600
#: SW-64b. The key of a run read and of a map session node. Absent while
#: ``AGENT_NOTICES_ORGS`` does not hold the bound org.
STEER_UNREAD_KEY = "steer_unread"
#: SW-64b. The meta key of the marker row of a bell on the task timeline.
UNREAD_BELL_META_KEY = "agent_notice_unread"
#: SW-64b. The most notices that one org bells in one tick, the oldest first.
UNREAD_BELL_MAX = 200


def steer_unread_sql(n: str, r: str) -> str:
    """The ONE rule of a counted notice, in SQL over the notice alias *n* and
    the run alias *r* (SW-64b): a steer or a pause from a person, not read,
    at least :data:`STEER_UNREAD_AFTER_S` seconds old by the database clock,
    on a task run of the same org whose status is in
    :data:`NOTICE_STATUSES`. A run that stops, ends or is deleted ends it."""
    kinds = ", ".join(f"'{k}'" for k in STEER_UNREAD_KINDS)
    statuses = ", ".join(f"'{s}'" for s in sorted(NOTICE_STATUSES))
    return (
        f"{r}.id = {n}.run_id AND {r}.organization_id = {n}.organization_id"
        f" AND {r}.task_id IS NOT NULL AND {r}.status IN ({statuses})"
        f" AND {n}.kind IN ({kinds}) AND {n}.sender_email IS NOT NULL"
        f" AND {n}.read_at IS NULL"
        f" AND {n}.created_at <= now() - make_interval(secs => {STEER_UNREAD_AFTER_S})"
    )


#: SW-64b. The count and the oldest ``created_at`` of the counted notices of
#: each run of a list. One query for the list.
_STEER_UNREAD_SQL = (
    "SELECT n.run_id, count(*) AS unread, min(n.created_at) AS oldest_at"
    "  FROM pm_agent_run_notices n, pm_agent_runs r"
    " WHERE n.run_id = ANY(CAST(:ids AS uuid[]))"
    f"  AND {steer_unread_sql('n', 'r')}"
    " GROUP BY n.run_id"
)


def steer_unread_on() -> bool:
    """True when ``AGENT_NOTICES_ORGS`` holds the bound tenant of the session.
    The org is the one of the session, never request input (R5)."""
    return agent_notices_allowed(current_tenant())


async def steer_unread_of(db: Any, run_ids: list[str]) -> dict[str, dict[str, Any]] | None:
    """``{run_id: {"count", "oldest_at"}}`` for each run of *run_ids*, or
    ``None`` while the flag is off for the bound org, so the caller adds no
    key. The caller read each run through the visibility of the viewer, so
    the line adds no visibility. It holds no body and no sender name."""
    if not steer_unread_on():
        return None
    out: dict[str, dict[str, Any]] = {
        str(i): {"count": 0, "oldest_at": None} for i in run_ids}
    if not out:
        return out
    rows = (await db.execute(text(_STEER_UNREAD_SQL), {"ids": list(out)})).fetchall()
    for row in rows:
        out[str(row.run_id)] = {"count": int(row.unread), "oldest_at": wire(row.oldest_at)}
    return out


def _bell_marked_sql(actor: str) -> str:
    """True in SQL when the notice ``n`` already has the marker of its bell:
    ONE ``system`` row on the task timeline by *actor*, with the notice id in
    its meta. A marker row is never a run activity, so it moves no clock of
    the run."""
    return (
        "EXISTS (SELECT 1 FROM pm_activities ma"
        " WHERE ma.task_id = r.task_id AND ma.type = 'system'"
        f"   AND ma.created_by = '{actor}'"
        f"   AND ma.meta ->> '{UNREAD_BELL_META_KEY}' = 'true'"
        "   AND ma.meta ->> 'agent_notice_id' = CAST(n.id AS text))"
    )


def unread_bell_sql(actor: str) -> str:
    """Step 6 of the sweep (SW-64b). The counted notices of the bound org with
    no marker yet, the oldest first. Binds ``:n``."""
    return (
        "SELECT n.id, n.run_id, n.sender_email, r.task_id, r.client_via,"
        "       extract(epoch FROM now() - n.created_at) AS age_s"
        "  FROM pm_agent_run_notices n, pm_agent_runs r"
        f" WHERE {steer_unread_sql('n', 'r')}"
        f"   AND NOT {_bell_marked_sql(actor)}"
        " ORDER BY n.created_at, n.id"
        " LIMIT :n"
    )


def unread_bell_still_sql(actor: str) -> str:
    """Under the lock of the notice: it still counts, and no marker exists
    yet. Binds ``:nid``."""
    return (
        "SELECT n.id FROM pm_agent_run_notices n, pm_agent_runs r"
        " WHERE n.id = CAST(:nid AS uuid)"
        f"  AND {steer_unread_sql('n', 'r')}"
        f"  AND NOT {_bell_marked_sql(actor)}"
    )


def unread_bell_lock_key(notice_id: Any) -> str:
    """The key of the advisory lock of the bell of one notice."""
    return f"agent_notice_unread:{notice_id}"


__all__ = [
    "NOTICES_KEY",
    "NOTICES_MAX",
    "NOTICE_KINDS",
    "PAUSE_WORDS",
    "STEER_UNREAD_AFTER_S",
    "STEER_UNREAD_KEY",
    "STEER_UNREAD_KINDS",
    "UNREAD_BELL_META_KEY",
    "UNREAD_KEY",
    "holds_steer_role",
    "mark_read",
    "may_steer",
    "notices_for",
    "notices_of_run",
    "notices_of_run_id",
    "own_agent",
    "person_may_steer_sql",
    "post_agent_notice",
    "steer_unread_of",
    "steer_unread_on",
    "steer_unread_sql",
    "unread_bell_lock_key",
    "unread_bell_sql",
    "unread_bell_still_sql",
]
