"""The runs of one Studio record (STU-D22c-1, ``ai_studio_rows/D22.md``).

The door op ``object:<name>.runs`` (``routes/studio/invoke.py``) calls
:func:`read_record_runs` after the gate of a get passed for the viewer. This
module holds the one statement that reads the link of migration 619. It
registers no route.

⚠️ It is not ``list_runs`` or ``get_run`` of ``runs.py``. Those routes show
each run of the org to each member who holds ``feature:workflows``. This read
answers the runs of ONE record, and only after the door checked that the
viewer reads that record.

The statement filters on ``organization_id`` beside RLS, and on the package
and the record. It orders by ``(started_at, id)``, oldest first. The answer
holds the id, the workflow name, the status, a closed trigger word and the two
times. It never holds ``trigger_payload``, ``variables``, ``node_results``,
``output``, ``error``, ``started_by`` or ``delivery_key``.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

__all__ = [
    "MAX_LIMIT",
    "TRIGGERS",
    "RecordRun",
    "RunPage",
    "UnknownCursor",
    "read_record_runs",
]

#: The most runs in one page, and the page of a body with no limit.
MAX_LIMIT = 50
DEFAULT_LIMIT = 50

#: The trigger word of a run, from the event type that started it. Each
#: other event type is ``other``.
_TRIGGER_OF = {
    "studio.record.created": "created",
    "studio.record.updated": "updated",
    "studio.record.deleted": "deleted",
    "studio.record.breached": "breach",
}
TRIGGERS: tuple[str, ...] = (*_TRIGGER_OF.values(), "other")


class UnknownCursor(Exception):
    """The ``after`` of a page is not a run of this record."""


@dataclass(frozen=True)
class RecordRun:
    """One run of a record, with no data of the run."""

    id: str
    workflow_name: str
    status: str
    trigger: str
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True)
class RunPage:
    """One page of the runs of a record, oldest first. ``next`` is the
    ``after`` of the next page, or None after the last run."""

    runs: tuple[RecordRun, ...]
    next: str | None


#: The runs that one viewer reads (D22c-1, fix round 3): the two cuts of the
#: history, on the history row of the write that caused the run.
#: With ``:cut`` true (a strict viewer of ``objects_store.record_gate``):
#: * A create, an update or a delete run shows only when its ``change_id``
#:   names a history row of this record that the history shows to the viewer:
#:   the predicate of ``objects_store._CHANGES_PAGE_SQL`` (a create and a
#:   delete always, an update only with a key of ``:keys``), from the scope
#:   start ``:since`` on. An update that changed no value has no row, as the
#:   history has none, so its run is cut.
#: * A breach run shows only when its rule is in ``:timers`` and its
#:   ``change_id`` (the last row at the scan) is at or after ``:since``.
#: * Each other run, and each run with no ``change_id``, is cut (fail closed).
#: The cursor and the page share it, so an ``after`` that the viewer cannot
#: read answers as a run of another record. ``payload->'changed'`` is never
#: read: it names each key of the write body, also an unchanged one.
_VISIBLE = """
   AND (CAST(:cut AS boolean) IS NOT TRUE
        OR (trigger_payload->>'event_type' IN
                ('studio.record.created', 'studio.record.updated', 'studio.record.deleted')
            AND EXISTS (
                SELECT 1 FROM studio_record_changes c
                 WHERE c.organization_id = CAST(:org AS uuid)
                   AND c.record_id = CAST(:rec AS uuid)
                   AND c.id = workflow_runs.change_id
                   AND (CAST(:since AS bigint) IS NULL OR c.id >= CAST(:since AS bigint))
                   AND (c.op <> 'update'
                        OR jsonb_exists_any(c.changes, CAST(:keys AS text[])))))
        OR (trigger_payload->>'event_type' = 'studio.record.breached'
            AND trigger_payload->>'rule' = ANY(CAST(:timers AS text[]))
            AND change_id IS NOT NULL
            AND (CAST(:since AS bigint) IS NULL OR change_id >= CAST(:since AS bigint))))
"""

# The cursor run must be a run of the same record of the same package, that
# the viewer reads.
_CURSOR_SQL = """
SELECT started_at, id
  FROM workflow_runs
 WHERE organization_id = CAST(:org AS uuid)
   AND package_id = CAST(:pkg AS uuid)
   AND record_id = CAST(:rec AS uuid)
   AND id = CAST(:after AS uuid)
""" + _VISIBLE

_PAGE_SQL = """
SELECT id, workflow_name, status, trigger_payload->>'event_type' AS event_type,
       started_at, finished_at
  FROM workflow_runs
 WHERE organization_id = CAST(:org AS uuid)
   AND package_id = CAST(:pkg AS uuid)
   AND record_id = CAST(:rec AS uuid)
   AND (CAST(:after AS uuid) IS NULL
        OR (started_at, id) > (CAST(:after_at AS timestamptz), CAST(:after AS uuid)))
""" + _VISIBLE + """ ORDER BY started_at, id
 LIMIT :n
"""


def _canon(value: str, what: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise ValueError(f"{what} must be a UUID") from None


async def read_record_runs(db: Any, *, organization_id: str, package_id: str,
                           record_id: str, after: str | None = None,
                           limit: int | None = None,
                           strict: bool = False,
                           shown: Collection[str] = (),
                           timers: Collection[str] = (),
                           since: int | None = None) -> RunPage:
    """One page of the runs of the record *record_id* of the package
    *package_id*, oldest first, with at most *limit* runs past the run
    *after*. The caller checked the gate of the record first. *db* is a
    session bound to *organization_id*.

    *strict*, *shown*, *timers* and *since* are the cuts of
    ``objects_store.record_gate`` for the viewer. *strict* False means no cut.

    Raises :class:`UnknownCursor` when *after* is not a run of this record,
    and ``ValueError`` for an id that is not a UUID or a limit out of range.
    Each check runs before the first statement, except the cursor read."""
    size = DEFAULT_LIMIT if limit is None else limit
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_LIMIT:
        raise ValueError(f"limit must be a whole number from 1 to {MAX_LIMIT}")
    binds: dict[str, Any] = {
        "org": _canon(organization_id, "organization_id"),
        "pkg": _canon(package_id, "package_id"),
        "rec": _canon(record_id, "record_id"),
        "after": None,
        "after_at": None,
        "n": size + 1,
        "cut": bool(strict),
        "keys": sorted(shown),
        "timers": sorted(timers),
        "since": since,
    }
    if after is not None:
        binds["after"] = _canon(after, "after")
        found = (await db.execute(text(_CURSOR_SQL), binds)).first()
        if found is None or found[0] is None:
            raise UnknownCursor(after)
        binds["after_at"] = found[0]
    rows = (await db.execute(text(_PAGE_SQL), binds)).all()
    page = rows[:size]
    runs = tuple(
        RecordRun(id=str(r[0]), workflow_name=str(r[1] or ""), status=str(r[2]),
                  trigger=_TRIGGER_OF.get(str(r[3] or ""), "other"),
                  started_at=r[4], finished_at=r[5])
        for r in page)
    return RunPage(runs, runs[-1].id if len(rows) > size else None)
