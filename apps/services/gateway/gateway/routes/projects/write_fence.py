"""Projects · the write fence of an agent session (WS-MCP SW-16b).

Spec: ``project-docs/specs/agent_coordination.md`` SW-16b.

**The flag.** ``AGENT_WRITE_FENCE_ORGS`` is a comma list of organization ids,
or ``*``. Empty means off, the default. :func:`fence_on` is the one reader. It
reads the settings at each call, so a SIGHUP reload of the gateway applies a
change. The organization comes from the session, never from the request (R5).

**Who the fence holds.** Only a signed MCP agent session that holds a task.
``relations.session_hold_binds`` gives the binds of the session, and
``relations.held_tasks_sql`` lists its held tasks by the ONE held-run rule of
SW-25. A person, an agent with no ``mcp:`` stamp or no connection, and an
agent session that holds no task are never fenced.

**Inside the fence.** A held task, or a descendant of one. One recursive
query climbs from the task through ``parent_task_id``, at most
``core.MAX_DEPTH`` steps, and a task past the cap is outside. The climb reads
each row, because the route already loaded the task through the visibility
seam. When one session holds more than one task, the fence is their union.

**The order.** Each route calls a check after its visibility load, so a
hidden task still answers 404. The check comes before any write. A refusal is
403, detail ``{"error": "outside_write_fence", "message": ...}``, and the
route writes nothing. The MCP edge maps the code to a fixed text of its own
(``agent_edge.tools.TEXT_WRITE_FENCE``).

The fence guides agents that cooperate. It is not a boundary against an
agent that holds the token (SW-34b). Fence: ``tests/unit/test_agent_write_fence_r8.py`` (R8).
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException
from gateway.routes.projects.core import MAX_DEPTH, load_visible_task
from gateway.routes.projects.relations import (
    held_tasks_sql,
    read_task_link,
    session_hold_binds,
)
from sqlalchemy import text

#: The code of the 403. The MCP edge keeps a copy
#: (``agent_edge.tools.WRITE_FENCE_CODE``), and a pin test holds them equal.
WRITE_FENCE = "outside_write_fence"

#: The message of the 403. The edge shows its own text.
REFUSED_TEXT = (
    "The write fence of this agent session refuses this change. Change only"
    " the tasks that you hold and their subtasks. Comment only on their"
    " direct parents. Make a new task for other work.")

#: ``fenced``: the session holds a task. ``inside``: each id of ``:fids``
#: that is a held task or a descendant of one. ``parents``: each id of
#: ``:fids`` that is the direct parent of a held task (the comment rule).
_FENCE_SQL = """
WITH RECURSIVE held AS ({held}),
up AS (
    SELECT t.id AS start_id, t.id, t.parent_task_id, 0 AS depth
      FROM pm_tasks t
     WHERE t.id = ANY(CAST(:fids AS uuid[]))
    UNION ALL
    SELECT up.start_id, p.id, p.parent_task_id, up.depth + 1
      FROM pm_tasks p
      JOIN up ON p.id = up.parent_task_id
     WHERE up.depth < :fdepth
)
SELECT EXISTS (SELECT 1 FROM held) AS fenced,
       ARRAY(SELECT DISTINCT up.start_id::text
               FROM up JOIN held ON held.task_id = up.id) AS inside,
       ARRAY(SELECT DISTINCT c.parent_task_id::text
               FROM pm_tasks c JOIN held ON held.task_id = c.id
              WHERE c.parent_task_id = ANY(CAST(:fids AS uuid[]))) AS parents
"""


def fence_on(organization_id: object) -> bool:
    """True when ``AGENT_WRITE_FENCE_ORGS`` names *organization_id*, or is
    ``*``. The ONE reader of the flag. Empty means off. An empty org and a
    fault of the settings read give False. The caller passes the org of the
    session, never a value from request input (R5)."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "agent_write_fence_orgs", "") or "")
    except Exception:
        return False
    entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
    return "*" in entries or org in entries


def _binds(user: Any) -> dict[str, Any] | None:
    """The held-run binds of a caller that the fence may hold, or ``None``.
    No query: a person and an org off the flag cost nothing."""
    binds = session_hold_binds(user)
    if binds is None or not fence_on(getattr(user, "organization_id", None)):
        return None
    return binds


def _ids(raw: Any) -> list[str]:
    """The ids of *raw* in one case. A value that is not an id drops out,
    because the visibility load of the route already refused it."""
    out: list[str] = []
    for value in raw:
        try:
            out.append(str(uuid.UUID(str(value))))
        except (TypeError, ValueError):
            continue
    return out


async def _outside(db: Any, binds: dict[str, Any], ids: list[str], *,
                   parents_ok: bool = False) -> tuple[bool, list[str]]:
    """``(fenced, outside)``: whether the session holds a task, and the ids of
    *ids* outside its fence. With *parents_ok*, the direct parent of a held
    task counts as inside (the comment rule)."""
    row = (await db.execute(
        text(_FENCE_SQL.format(held=held_tasks_sql())),
        {"fids": ids, "fdepth": MAX_DEPTH, **binds},
    )).fetchone()
    if row is None or not row.fenced:
        return False, []
    inside = set(row.inside or [])
    if parents_ok:
        inside |= set(row.parents or [])
    return True, [i for i in ids if i not in inside]


def _refuse() -> None:
    raise HTTPException(status_code=403, detail={
        "error": WRITE_FENCE, "message": REFUSED_TEXT})


async def outside_of(db: Any, user: Any, task_ids: Any) -> set[str]:
    """The ids of *task_ids* that are outside the fence of the caller's
    session, in one query, for a route that changes many tasks at once (the
    batch path of MCP-G28b). The ids are in the form of ``str(uuid)``. The
    route loaded each task through the visibility seam first, so a hidden
    task never reaches this check. A person, an org off the flag and a
    session with no MCP stamp get an empty set with no query. A fenced
    session that holds no task runs the one query and gets an empty set, as
    :func:`check_task` does."""
    binds = _binds(user)
    if binds is None:
        return set()
    ids = _ids(task_ids)
    if not ids:
        return set()
    fenced, outside = await _outside(db, binds, ids)
    return set(outside) if fenced else set()


async def check_task(db: Any, user: Any, *task_ids: Any) -> None:
    """Refuse with 403 when one of *task_ids* is outside the fence of the
    caller's session. The route loaded each task through the visibility seam
    first. A person, an org off the flag and a session with no MCP stamp pass
    with no query. A flag-on MCP session that holds no task runs the one
    held-task query, and passes."""
    binds = _binds(user)
    if binds is None:
        return
    ids = _ids(task_ids)
    if not ids:
        return
    fenced, outside = await _outside(db, binds, ids)
    if fenced and outside:
        _refuse()


async def check_parent(db: Any, user: Any, parent_id: Any, *,
                       vis: Any = None) -> None:
    """The new parent of a create or a move is inside the fence.

    A null parent counts as outside: a fenced session never moves a task to
    the top. With *vis*, the parent loads through the visibility seam first,
    so a hidden parent still answers 404. Without it, the caller already
    loaded it (``tasks.create_task_in``)."""
    binds = _binds(user)
    if binds is None:
        return
    if not parent_id:
        fenced, _ = await _outside(db, binds, [])
        if fenced:
            _refuse()
        return
    if vis is not None:
        await load_visible_task(db, vis, str(parent_id))
    await check_task(db, user, parent_id)


async def check_comment(db: Any, user: Any, task_id: Any) -> None:
    """The task of a comment is inside the fence, or it is the direct parent
    of a held task. The route loaded the task (or the comment) first."""
    binds = _binds(user)
    if binds is None:
        return
    ids = _ids([task_id])
    if not ids:
        return
    fenced, outside = await _outside(db, binds, ids, parents_ok=True)
    if fenced and outside:
        _refuse()


def owned_end(source_id: Any, target_id: Any, link_type: str) -> Any:
    """The end of a link that the link changes. For ``blocks``, the target,
    which is the task that waits. For each other type, the source."""
    return target_id if link_type == "blocks" else source_id


async def check_link(db: Any, user: Any, source_id: Any, target_id: Any,
                     link_type: str) -> None:
    """The owned end of a link (:func:`owned_end`) is inside the fence. The
    route loaded both ends through the visibility seam first."""
    await check_task(db, user, owned_end(source_id, target_id, link_type))


async def check_link_removal(db: Any, user: Any, vis: Any, task_id: str,
                             link_id: str) -> None:
    """The owned end of the link that a removal names is inside the fence.

    It reads the link through the far-end visibility clause of the removal
    (``relations.read_task_link``). A link that the caller cannot read, or
    that does not exist, passes here, and the removal answers 404."""
    if _binds(user) is None or not _ids([link_id]) or not _ids([task_id]):
        return
    link = await read_task_link(db, task_id, link_id, far_end_vis=vis)
    if link is None:
        return
    await check_link(db, user, link.source_task_id, link.target_task_id,
                     str(link.link_type))


__all__ = [
    "REFUSED_TEXT",
    "WRITE_FENCE",
    "check_comment",
    "check_link",
    "check_link_removal",
    "check_parent",
    "check_task",
    "fence_on",
    "outside_of",
    "owned_end",
]
