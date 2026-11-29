"""The review routes of the graph (WS-KG KG-23a).

Spec: ``project-docs/specs/knowledge_graph.md`` §4.2, §4.4, §8, §13.5 and the
KG-23a row of §9.

    GET  /knowledge/graph/review                    the candidate sets
    POST /knowledge/graph/edges/{edge_id}/confirm   keep one candidate
    POST /knowledge/graph/edges/{edge_id}/unconfirm undo a confirm
    POST /knowledge/graph/edges/{edge_id}/remove    remove one edge (§4.4)
    POST /knowledge/graph/edges/{edge_id}/restore   undo a removal

**The gates, in order.** The router gate of ``/knowledge`` runs first
(``KNOWLEDGE_ENABLED``, ``KNOWLEDGE_ORGS`` and ``feature:knowledge``). Then
an org off ``GRAPH_REVIEW_ORGS`` gets 404, so a dark feature does not show.
Then a member without ``knowledge:manage`` gets 403. The org comes from
``user.organization_id`` and row level security, never from the request.

**Visibility of what exists (§13.5, D236.2).** The read shows a candidate set
only when ``visibility.open_refs`` opens its source and every candidate, as
the manager. A set with one hidden end gives no row and adds nothing to
``count``. Each act first reads its row and the rows that it touches
(``graph.edge_set``), and opens each end. A hidden end answers 404, the same
as no row. A confirm then removes only the rows that it opened. The answers
hold ids and relation codes only. The screen of KG-23b reads each name live,
as the manager.

The SQL lives in ``gateway/kb_entities/graph.py``. This module holds none.
Fences: ``tests/unit/test_kg_link_confirm.py`` and, against a real database,
``tests/unit/test_kg_link_confirm_r8.py``.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway.kb_entities import graph, visibility
from gateway.routes.knowledge import core
from gateway.routes.knowledge.core import router

#: The most candidate sets that one read answers.
SETS_MAX = 200


def _gate(user: UserContext) -> None:
    """404 for an org off ``GRAPH_REVIEW_ORGS``, then 403 without
    ``knowledge:manage``."""
    if not graph.review_allowed(user.organization_id):
        raise core.not_found()
    if not core.is_manager(user):
        raise core.forbidden("The graph review needs knowledge:manage.")


def shown_sets(sets: list[graph.ReviewSet], opened: set[str]) -> list[graph.ReviewSet]:
    """The sets whose source and every candidate are in *opened*. Pure."""
    return [s for s in sets if all(r in opened for r in s.refs)]


def set_dict(s: graph.ReviewSet) -> dict[str, Any]:
    """One set as the route answers it: ids and codes, never a name."""
    return {
        "source": {"kind": s.source_kind, "id": s.source_id},
        "relation": s.relation,
        "confidence": s.confidence,
        "candidates": [{"edge_id": c.id, "kind": c.target_kind, "id": c.target_id}
                       for c in s.candidates],
    }


@router.get("/graph/review")
async def review(
    limit: int = Query(50, ge=1, le=SETS_MAX),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The candidate sets that the manager can open in full.

    ``count`` counts the shown sets among the first ``graph.MAX_REVIEW_ROWS``
    AMBIGUOUS rows. ``more`` is true when more shown sets exist than
    ``limit``.
    """
    _gate(user)
    async with core._tenant_session() as db:
        sets = await graph.review_sets(db, user)
    refs = list(dict.fromkeys(r for s in sets for r in s.refs))
    opened = await visibility.open_refs(user, refs) if refs else set()
    shown = shown_sets(sets, opened)
    return {"sets": [set_dict(s) for s in shown[:limit]], "count": len(shown),
            "more": len(shown) > limit}


async def _opened_set(user: UserContext, edge_id: str) -> graph.EdgeSet:
    """The row and the rows that an act on it touches, when the manager opens
    each end. 404 otherwise."""
    if core.parse_id(edge_id) is None:
        raise core.not_found()
    async with core._tenant_session() as db:
        found = await graph.edge_set(db, user, edge_id)
    if found is None:
        raise core.not_found()
    refs = found.refs
    opened = await visibility.open_refs(user, refs)
    if any(r not in opened for r in refs):
        raise core.not_found()
    return found


def _conflict(detail: str) -> HTTPException:
    """409: the row is in no state for the act."""
    return HTTPException(status_code=409, detail=detail)


@router.post("/graph/edges/{edge_id}/confirm")
async def confirm(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Keep this candidate. The other candidates of its set are removed."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    async with core._tenant_session() as db:
        done = await graph.confirm_edge(db, user, found.edge.id, siblings=found.others)
    if done is None:
        raise _conflict("Only a live AMBIGUOUS or EXTRACTED row of the resolver confirms.")
    return {"edge_id": done.edge_id, "removed": list(done.changed)}


@router.post("/graph/edges/{edge_id}/unconfirm")
async def unconfirm(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Undo a confirm. The removed candidates of its set are live again."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    async with core._tenant_session() as db:
        done = await graph.unconfirm_edge(db, user, found.edge.id)
    if done is None:
        raise _conflict("Only a confirmed row unconfirms.")
    return {"edge_id": done.edge_id, "restored": list(done.changed)}


@router.post("/graph/edges/{edge_id}/remove")
async def remove(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Remove one graph edge (§4.4). No sweep writes it again."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    async with core._tenant_session() as db:
        done = await graph.remove_edge(db, user, found.edge.id)
    if not done:
        raise _conflict("The edge is removed already.")
    return {"edge_id": found.edge.id, "removed": True}


@router.post("/graph/edges/{edge_id}/restore")
async def restore(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Bring back an edge that an admin removed. A candidate that a confirm
    removed comes back through the unconfirm of its kept row."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    async with core._tenant_session() as db:
        done = await graph.restore_edge(db, user, found.edge.id)
    if not done:
        raise _conflict("Only a row that an admin removed restores.")
    return {"edge_id": found.edge.id, "removed": False}
