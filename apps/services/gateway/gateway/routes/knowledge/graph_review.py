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

**The set.** A candidate set is the candidates of one identifier of one
source (``graph.row_keys``). A kept row of that identifier shows in the set
with ``kept``, and a confirm of another candidate refuses with 409.

**The read pages.** It reads the sources in ``(source_kind, source_id)``
order, one page of ``graph.REVIEW_PAGE_SOURCES`` at a time. It stops at
``limit`` shown sets, at the end, or after ``graph.MAX_REVIEW_SCAN`` rows.
``next`` is an opaque cursor for the next request, and ``more`` is true
when one is given. Hidden sets so never fill the read for good.

**Visibility of what exists (§13.5, D236.2).** The read shows a candidate set
only when ``visibility.open_refs`` opens its source and every candidate, as
the manager. A set with one hidden end gives no row and adds nothing to
``count``, the number of sets in the answer. Each act first reads its row and the rows that it touches
(``graph.edge_set``), and opens each end. A hidden end answers 404, the same
as no row. A confirm then removes only the rows that it opened. The answers
hold ids, relation codes and scores only. The screen of KG-23b reads each name live,
as the manager.

**Two acts at once.** Each act locks its rows in id order. A deadlock or a
serialization failure still answers 409, and a retry is safe.

The SQL lives in ``gateway/kb_entities/graph.py``. This module holds none.
Fences: ``tests/unit/test_kg_link_confirm.py`` and, against a real database,
``tests/unit/test_kg_link_confirm_r8.py``.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.edge_vocabulary import LIVE_EVIDENCE
from fastapi import Depends, HTTPException, Query
from gateway.connections import store
from gateway.kb_entities import graph, visibility
from gateway.routes.knowledge import core
from gateway.routes.knowledge.core import router
from sqlalchemy.exc import DBAPIError

#: The most candidate sets that one read answers.
SETS_MAX = 200

#: A deadlock (40P01) or a serialization failure (40001). Postgres rolled the
#: transaction back, so the same request can run again.
_RETRY_STATES = frozenset({"40P01", "40001"})


def _gate(user: UserContext) -> None:
    """404 for an org off ``GRAPH_REVIEW_ORGS``, then 403 without
    ``knowledge:manage``."""
    if not graph.review_allowed(user.organization_id):
        raise core.not_found()
    if not core.is_manager(user):
        raise core.forbidden("The graph review needs knowledge:manage.")


def encode_cursor(source: tuple[str, str], org: str) -> str:
    """The sealed cursor after *source*, for the org *org*.

    The last source of a page is often one that the manager cannot open, so
    the cursor is Fernet ciphertext (``connections.store.seal_value``), never
    plain JSON. Existence is data (§13.5 point 3). The org is sealed in, and a
    cursor of another org does not open.
    """
    raw = json.dumps([org, source[0], source[1]], separators=(",", ":"))
    return store.seal_value(raw)


def decode_cursor(value: str | None, org: str) -> tuple[str, str] | None:
    """The source of a cursor, or None for no cursor. 400 for a bad one."""
    if not value:
        return None
    plain = store.open_value(value)
    try:
        got = json.loads(plain) if plain is not None else None
    except ValueError:
        got = None
    if not (isinstance(got, list) and len(got) == 3 and all(isinstance(x, str) for x in got)
            and got[0] == org):
        raise HTTPException(status_code=400, detail="Not a review cursor.")
    return got[1], got[2]


def set_dict(s: graph.ReviewSet, *, scored: bool = False) -> dict[str, Any]:
    """One set as the route answers it: ids, codes and scores, never a name.

    ``suggestion`` is the edge id of the pick of KG-22a (``graph.suggestion_of``),
    or null for "no clear match". ``score`` is the confidence of each row.
    *scored* is ``graph.name_match_allowed`` of the org. With the scorer
    off, ``suggestion`` is null: an unconfirm can leave a row at 1.0 that
    no scorer wrote (KG-22a-2)."""
    return {
        "source": {"kind": s.source_kind, "id": s.source_id},
        "relation": s.relation,
        "confidence": s.confidence,
        "suggestion": graph.suggestion_of(s) if scored else None,
        "candidates": [{"edge_id": c.id, "kind": c.target_kind, "id": c.target_id,
                        "kept": c.kept,
                        "score": round(float(c.confidence), graph.probable.SCORE_PLACES)}
                       for c in s.candidates],
    }


@router.get("/graph/review")
async def review(
    limit: int = Query(50, ge=1, le=SETS_MAX),
    after: str | None = Query(None, max_length=2000),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The candidate sets that the manager can open in full, from *after* on.

    A page ends at a source, so the sets of one source never split. It holds
    more than ``limit`` sets only when one source alone has more.
    """
    _gate(user)
    org = core.org_of(user)
    cursor = decode_cursor(after, org)
    shown: list[graph.ReviewSet] = []
    scanned = 0
    while True:
        async with core._tenant_session() as db:
            page = await graph.review_page(db, user, after=cursor)
        if not page.sources:
            cursor = None
            break
        refs = list(dict.fromkeys(r for sets in page.sets.values() for s in sets
                                  for r in s.refs))
        opened = await visibility.open_refs(user, refs) if refs else set()
        full = False
        for source in page.sources:
            mine = [s for s in page.sets.get(source, []) if all(r in opened for r in s.refs)]
            if shown and len(shown) + len(mine) > limit:
                full = True
                break
            shown.extend(mine)
            cursor = source
            if len(shown) >= limit:
                full = source != page.sources[-1] or not page.end
                break
        scanned += page.rows
        if full:
            break
        if page.end:
            cursor = None
            break
        if scanned >= graph.MAX_REVIEW_SCAN:
            break
    nxt = encode_cursor(cursor, org) if cursor is not None else None
    scored = graph.name_match_allowed(org)
    return {"sets": [set_dict(s, scored=scored) for s in shown], "count": len(shown),
            "more": nxt is not None, "next": nxt}


async def _opened_set(user: UserContext, edge_id: str) -> graph.EdgeSet:
    """The row and the rows that an act on it touches, when the manager opens
    each end. 404 otherwise."""
    if core.parse_id(edge_id) is None:
        raise core.not_found()
    async with core._tenant_session() as db:
        found = await graph.edge_set(db, user, edge_id)
    # BRAIN-7: a link that the field of a record holds is no guess to review.
    # Two open ends do not prove that the manager may read that field.
    if found is None or found.edge.relation in LIVE_EVIDENCE:
        raise core.not_found()
    refs = found.refs
    opened = await visibility.open_refs(user, refs)
    if any(r not in opened for r in refs):
        raise core.not_found()
    return found


def _sqlstates(exc: BaseException) -> set[str]:
    codes: set[str] = set()
    seen: BaseException | None = exc
    while seen is not None:
        code = getattr(seen, "sqlstate", None) or getattr(seen, "pgcode", None)
        if isinstance(code, str):
            codes.add(code)
        seen = getattr(seen, "orig", None) or seen.__cause__
    return codes


async def _act(fn: Callable[[Any], Awaitable[Any]]) -> Any:
    """Run *fn(db)* in one tenant session. A deadlock or a serialization
    failure answers 409: nothing was written, and a retry is safe."""
    try:
        async with core._tenant_session() as db:
            return await fn(db)
    except DBAPIError as exc:
        if _sqlstates(exc) & _RETRY_STATES:
            raise HTTPException(status_code=409, headers={"Retry-After": "1"},
                                detail="Another review act changed this set. Try again.") from exc
        raise


def _conflict(detail: str) -> HTTPException:
    """409: the row is in no state for the act."""
    return HTTPException(status_code=409, detail=detail)


@router.post("/graph/edges/{edge_id}/confirm")
async def confirm(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Keep this candidate. The other candidates of its identifier are removed."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    done = await _act(lambda db: graph.confirm_edge(db, user, found.edge.id,
                                                    siblings=found.others))
    if done is None:
        raise _conflict("Only a live candidate of the resolver confirms, in a set "
                        "with no kept row.")
    return {"edge_id": done.edge_id, "removed": list(done.changed)}


@router.post("/graph/edges/{edge_id}/unconfirm")
async def unconfirm(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Undo a confirm. The removed candidates of its set are live again."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    done = await _act(lambda db: graph.unconfirm_edge(db, user, found.edge.id))
    if done is None:
        raise _conflict("Only a confirmed row unconfirms.")
    return {"edge_id": done.edge_id, "restored": list(done.changed)}


@router.post("/graph/edges/{edge_id}/remove")
async def remove(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Remove one graph edge (§4.4). No sweep writes it again."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    if not await _act(lambda db: graph.remove_edge(db, user, found.edge.id)):
        raise _conflict("The edge is removed already.")
    return {"edge_id": found.edge.id, "removed": True}


@router.post("/graph/edges/{edge_id}/restore")
async def restore(edge_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Bring back an edge that an admin removed. A candidate that a confirm
    removed comes back through the unconfirm of its kept row."""
    _gate(user)
    found = await _opened_set(user, edge_id)
    if not await _act(lambda db: graph.restore_edge(db, user, found.edge.id)):
        raise _conflict("Only a row that an admin removed restores.")
    return {"edge_id": found.edge.id, "removed": False}
