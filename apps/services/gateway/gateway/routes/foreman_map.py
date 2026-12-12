"""``GET /foreman/map``: the one read of the Foreman screen (FORGE-W12a, task 6204).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2. The edge door
``agent_edge.foreman_map_door`` signs a call and forwards it here.

The token of a Foreman holds ``box:runner`` and nothing else (Q18). So it
cannot call ``get_agent_map`` or ``list_agent_machines``. This module calls
the SAME two reads for the member of the box connection. It holds no SQL, no
second query and no cache:

* ``map`` is the answer of ``agents_overview`` with ``shape=map``
  (``projects/agent_summary.py``). The visibility is that of the map for the
  signed connection of the box, so a task that the member cannot see never
  shows.
* ``machines`` is the answer of ``list_agent_machines``
  (``box_health.py``) for the OWN boxes of the member. The read never widens
  to the organization: the caller here never counts as a holder of
  ``data:org:read``.

**Who calls.** A connection of credential ``box`` that holds ``box:runner``,
at branch 0 (``agent_oauth.BOX_READ_ROUTES``) and again here
(``box_health._box_caller``). Any other caller gets 403 ``box_only``.

**The answer.** ``map``, ``machines`` and ``me``, the address of the member
of the box. The edge reads ``me`` to mark the own values, and drops it.

**Dark.** 404 while ``AGENT_BOX_HEALTH_ORGS`` does not hold the org (the
router gate). Then the ONE 404 of the map while ``AGENTS_VIEW_ORGS`` or
``AGENT_MAP_ORGS`` leaves the org out. Fences:
``tests/unit/test_foreman_map_door.py`` and
``tests/unit/test_foreman_map_door_r8.py``.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from fastapi import APIRouter, Depends
from gateway.routes.box_health import _box_caller, list_agent_machines, require_box_health
from gateway.routes.projects.agent_summary import agents_overview

#: The permission that widens the machines read to the organization. The read
#: of this route never takes it.
_ORG_READ = "data:org:read"

router = APIRouter(
    prefix=agent_oauth.FOREMAN_MAP_ROUTE, tags=["foreman"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
)


def own_boxes_only(user: UserContext) -> UserContext:
    """*user* with an exact deny of ``data:org:read``. A deny of the same
    pattern beats each grant (``EffectiveAccess.decide``), so the machines
    read keeps the boxes of the member only."""
    access = user.access
    narrowed = dataclasses.replace(access, denied=access.denied | {_ORG_READ})
    return dataclasses.replace(user, access=narrowed)


@router.get("")
async def foreman_map(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The map and the own machines of the member of the calling box. 403
    ``box_only`` for any other caller, and the ONE 404 of the map read."""
    _seat, member = _box_caller(user)
    found = await agents_overview(
        shape="map", project_id=None, show_quiet=None, detail=None, session=None,
        pr=None, run=None, days=None, user=user)
    machines = await list_agent_machines(user=own_boxes_only(user))
    # FORGE-W12a: `me` is the address of the member of the box, from the
    # signed connection. The edge turns it into the word `you` and never
    # sends it on.
    return {"map": found, "machines": machines, "me": member}


__all__ = ["foreman_map", "own_boxes_only", "router"]
