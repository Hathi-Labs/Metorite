"""Projects · the results of one agent run (FORGE-W5, ``metorite_forge.md`` §11.6).

    GET /projects/agent-runs/{run_id}  →  {run: {..., results: {files, links}}, ...}

A **result** is a file or a link that somebody added to the task while the run
lived. The agent has nothing more to do: it attaches a file or links a pull
request, and the task card draws one tile for each.

* **Files** are the rows of ``pm_task_attachments`` joined to ``attachments``,
  in the shape of :func:`attachments.descriptor`, so the card opens them as it
  opens a file of the Files tab.
* **Links** are the rows of ``pm_task_refs``, with ``state`` and
  ``checks_state`` that the GitHub App fills (``github_sync.py``).

**The window.** From the creation of the run to the end of the run, plus
:data:`GRACE_MINUTES`, because a link may be added a moment after the finish. An
open run has no end, so its window stays open.

**Visibility.** The caller of :func:`results_of` has loaded the run through
``_load_visible_run``, so the task is one the caller sees. Each query names the
task of the run, and RLS binds the tenant. Each query is bounded by
:data:`MAX_RESULTS` and keeps the NEWEST rows, oldest first. Only rows that the
member of the run added count.
"""

from __future__ import annotations

from typing import Any

from gateway.routes.projects.attachments import descriptor
from sqlalchemy import text

#: The most files, and the most links, that one read of a run carries.
MAX_RESULTS = 20
#: A link that the agent adds just after its finish still counts.
GRACE_MINUTES = 5

# The NEWEST rows of the window, shown oldest first. Only what the member of the
# run added: a file or a link of another member who worked on the task in the
# same time is no result of this session (``added_by``, ``created_by``).
_FILES_SQL = f"""
SELECT * FROM (
  SELECT a.id, a.name, a.mime, a.size_bytes, ta.added_by, ta.created_at
    FROM pm_task_attachments ta
    JOIN attachments a ON a.id = ta.attachment_id
   WHERE ta.task_id = CAST(:tid AS uuid)
     AND lower(ta.added_by) = lower(:member)
     AND ta.created_at >= CAST(:since AS timestamptz)
     AND (CAST(:until AS timestamptz) IS NULL
          OR ta.created_at <= CAST(:until AS timestamptz) + interval '{GRACE_MINUTES} minutes')
   ORDER BY ta.created_at DESC
   LIMIT {MAX_RESULTS}
) newest
ORDER BY created_at
"""

# A link is the member's by ``created_by``, or the agent's by its stamp ``via``.
_LINKS_SQL = f"""
SELECT * FROM (
  SELECT r.id, r.kind, r.provider, r.ref, r.url, r.title, r.state, r.checks_state,
         r.merged_at, r.created_at
    FROM pm_task_refs r
   WHERE r.task_id = CAST(:tid AS uuid)
     -- CRX 8a: a link to a CRM record is no result of an agent.
     AND r.kind <> 'crm_record'
     AND (lower(r.created_by) = lower(:member)
          OR (CAST(:via AS text) IS NOT NULL AND r.via = CAST(:via AS text)))
     AND r.created_at >= CAST(:since AS timestamptz)
     AND (CAST(:until AS timestamptz) IS NULL
          OR r.created_at <= CAST(:until AS timestamptz) + interval '{GRACE_MINUTES} minutes')
   ORDER BY r.created_at DESC
   LIMIT {MAX_RESULTS}
) newest
ORDER BY created_at
"""


def _stamp(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def link_out(row: Any) -> dict[str, Any]:
    """One link as the card draws it. ``number`` and ``repo`` come from a
    pull request reference of the form ``owner/repo#123``."""
    ref = str(row.ref or "")
    repo, _, number = ref.rpartition("#")
    return {
        "id": str(row.id),
        "kind": row.kind,
        "provider": row.provider,
        "ref": ref,
        "repo": repo or None,
        "number": int(number) if number.isdigit() else None,
        "url": row.url,
        "title": row.title,
        "state": row.state,
        "checks_state": row.checks_state,
        "merged_at": _stamp(row.merged_at),
        "created_at": _stamp(row.created_at),
    }


async def results_of(db: Any, run: Any) -> dict[str, list[dict[str, Any]]]:
    """``{files, links}`` for the run ROW *run* (``pm_agent_runs``).

    The times stay ``datetime`` values, as the driver types them. The session
    is the tenant session of the read, and the caller has checked that the
    caller sees the task."""
    since = getattr(run, "created_at", None)
    task_id = getattr(run, "task_id", None)
    if since is None or task_id is None:
        return {"files": [], "links": []}
    params = {
        "tid": str(task_id), "since": since, "until": getattr(run, "ended_at", None),
        "member": getattr(run, "member_email", "") or "",
        "via": getattr(run, "client_via", None),
    }
    files = (await db.execute(text(_FILES_SQL), params)).fetchall()
    links = (await db.execute(text(_LINKS_SQL), params)).fetchall()
    return {"files": [descriptor(r) for r in files], "links": [link_out(r) for r in links]}
