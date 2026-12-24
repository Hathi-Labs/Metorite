"""Projects · the one suggestion of the capacity advisor on the map read (AMR-18, task 4301).

Spec: ``project-docs/specs/agent_coordination.md`` §5.12, the row AMR-18, and
``software_factory.md`` §6.2 (SF-12, the pure advisor).

    GET /projects/agents/overview?shape=map&detail=summary|tree&project_id=...

The summary read and the tree read of a project get one more field,
``advice``: at most ONE suggestion (:data:`MAP_ADVICE_KEYS`), or null. The
plain map, ``session=`` and a read with no ``project_id`` get no such key, so
``agent_summary.MAP_KEYS`` does not change.

Rules, and why:

* **No new read of runs.** :func:`attach_capacity_advice` reads only
  ``answer["runs"][*].waiting_ref`` and ``answer["viewer"]``. The ONE ``seen``
  text of the map already decided those runs. Each other read goes through
  its one seam, and only for an admin: the project name
  (``core.load_visible_project``), the machines and the ready count.
* **D12.** ``_wait_ref_out`` shows a member address only to that member and
  to an admin. So only an admin gets the person waits. Any other viewer gets
  ``advice: null``, because a count by a hidden name would leak it.
* **The machines (MCAP-4b, task 5290).** While ``AGENT_BOX_HEALTH_ORGS``
  holds the org, the rows of ``box_health.list_agent_machines``: the one read
  of the machine record, with its tenancy and its SW-77b rule of who sees
  which box. Flag off, the source is ``None``, so rules 2 and 4 cannot fire
  and the advice is as before.
* **The ready count (MCAP-4b).** ``plan_analysis.project_ready_count``: the
  ready slices of the visible epics of the project, less the tasks with an
  open run (SF-12). It is read only when a machine is idle or blocked by
  quota (``capacity_advice.ready_count_matters``), because no other rule
  reads it.
* **Rules 2, 3 and 4.** Rules 1 and 5 wait for AMR-15 and SF-10, so their
  sources stay ``None``.
* **The server decides the tone** (:data:`ADVICE_WARN_KINDS`). The client
  never works out a tone.
* **R5.** The org comes from the session of the caller, never from the
  request. The module names no table of the machine record (SW-77).
* **It only suggests.** No start, stop or assign (D-PC-13, D237.5).
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from acb_common.capacity_advice import (
    CapacityAdvice,
    CapacityScope,
    Machine,
    PersonWaits,
    advise_capacity,
    machine_of,
    ready_count_matters,
)
from fastapi import HTTPException
from gateway.routes.projects.core import (
    _tenant_session,
    load_visible_project,
    resolve_visibility,
)

#: The keys of ``advice`` on the map read, in this order.
MAP_ADVICE_KEYS: tuple[str, ...] = (
    "kind", "subject_kind", "subject", "subject_label", "reason", "action", "numbers", "tone",
)

#: The kinds of advice that read ``warn``. Every other kind reads ``neutral``.
ADVICE_WARN_KINDS: frozenset[str] = frozenset({"quota_blocked"})

#: The viewer level of the map that may see the person waits (D12).
ADVICE_VIEWER = "admin"


def advice_tone(kind: str) -> str:
    """``warn`` for a kind in :data:`ADVICE_WARN_KINDS`, else ``neutral``."""
    return "warn" if kind in ADVICE_WARN_KINDS else "neutral"


def person_waits_of(runs: Any) -> tuple[PersonWaits, ...]:
    """The open waits on each member, from the listed runs of one map answer.

    A run counts when its ``waiting_ref`` has the kind ``member`` and a target
    that is not null. The map read already sends a ref only while the run
    waits, so a stale wait does not count."""
    counts: Counter[str] = Counter()
    for run in runs or ():
        ref = run.get("waiting_ref") if isinstance(run, dict) else None
        if not isinstance(ref, dict) or ref.get("kind") != "member":
            continue
        target = ref.get("target")
        if isinstance(target, str) and target.strip():
            counts[target.strip().lower()] += 1
    return tuple(PersonWaits(member=m, open_waits=n) for m, n in sorted(counts.items()))


def advice_out(advice: CapacityAdvice | None) -> dict[str, Any] | None:
    """The ``advice`` value of the map read (:data:`MAP_ADVICE_KEYS`), or None."""
    if advice is None:
        return None
    return {
        "kind": advice.kind,
        "subject_kind": advice.subject_kind,
        "subject": advice.subject,
        "subject_label": advice.subject_label,
        "reason": advice.reason,
        "action": advice.action,
        "numbers": dict(advice.numbers),
        "tone": advice_tone(advice.kind),
    }


async def _project_facts(
    user: Any, project_id: str, with_ready: bool,
) -> tuple[str, int | None] | None:
    """The name of the project and, when *with_ready*, its ready count, in one
    tenant session, through the one visibility seam. None when the caller
    cannot see the project (the map read answered 404 before, so it is rare)."""
    from gateway.routes.projects.plan_analysis import project_ready_count

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        try:
            row = await load_visible_project(db, vis, project_id)
        except HTTPException:
            return None
        ready = await project_ready_count(db, vis, project_id) if with_ready else None
    return str(getattr(row, "name", "") or ""), ready


async def _visible_machines(user: Any) -> tuple[Machine, ...] | None:
    """MCAP-4b. The machines that the caller may see, or None while
    ``AGENT_BOX_HEALTH_ORGS`` does not hold the org. The one read of the
    machine record (``box_health.list_agent_machines``) decides the rows."""
    from acb_auth import agent_oauth
    from gateway.routes import box_health

    if not agent_oauth.box_health_allowed(getattr(user, "organization_id", None)):
        return None
    answer = await box_health.list_agent_machines(user=user)
    return tuple(machine_of(m) for m in answer.get("machines") or ())


async def attach_capacity_advice(
    answer: dict[str, Any], project_id: str | None, user: Any,
) -> dict[str, Any]:
    """Set ``advice`` on a summary or tree answer of one project, in place.

    With no *project_id*, the answer gets no key. A viewer that is not an
    admin gets ``advice: null`` (D12). An admin gets the first rule of the
    advisor that fires, or null. The sources are the person waits, the
    machines and the ready count (MCAP-4b)."""
    if project_id is None:
        return answer
    advice: dict[str, Any] | None = None
    if answer.get("viewer") == ADVICE_VIEWER:
        waits = person_waits_of(answer.get("runs"))
        machines = await _visible_machines(user)
        with_ready = machines is not None and ready_count_matters(machines)
        # With no wait and no use for a ready count, no rule can fire: no read.
        if waits or with_ready:
            facts = await _project_facts(user, project_id, with_ready)
            if facts is not None:
                name, ready = facts
                advice = advice_out(advise_capacity(CapacityScope(
                    project_id=project_id, project_name=name, person_waits=waits,
                    machines=machines, ready_count=ready)))
    answer["advice"] = advice
    return answer
