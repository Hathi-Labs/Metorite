"""Similar tasks: one read in three layers (WS-SF SF-2, task 4308).

Spec: ``project-docs/specs/software_factory.md`` §3.2.

:func:`find_similar_tasks` answers "is this report a known task?". The route
``GET /projects/search/similar`` (``search.py``), the chat tool and the MCP
tool ``find_similar_tasks`` read it, and SF-3 (the triage verdict) builds on
it. It writes nothing.

**The three layers.**

1. **Exact.** A capture with the same ``source`` and ``source_ref`` in
   ``pm_intake`` (TKT-3). The source matches with no case, and the reference
   matches as it is. No unique key exists, so each such capture is a hit, the
   oldest first. Score 1.0. The failure fingerprint is not a layer here: SF-21
   sends it as a ``source_ref``.
2. **Similar.** The nearest tasks by the SF-1 vector, through
   ``task_vectors.nearest`` only. Score ``1 - cosine distance``, from 0 to 1.
   This layer runs only while ``TASK_VECTORS_ORGS`` names the org. A search
   by a task reads its stored vector (``task_vectors.stored_vector``), so it
   sends no embed call. A search by text uses the vector that the caller made
   with :func:`query_vector` BEFORE it opened its session, because no session
   may stay open across a call of the embed door. :func:`query_vector` makes
   no call for an org off ``TASK_VECTORS_ORGS``, and none for an outside agent
   (``user.agent``, AD-11).
3. **Lexical.** The plain-text search arms of ``filters.text_match_clause``,
   ranked by the count of words held (``search._partial_clauses``, the HRD-4
   arms). The words are the first :data:`MAX_WORDS` distinct words of
   :data:`MIN_WORD` letters or more. A hit holds at least half of them. Score
   ``held / words``. Only a Bug or Ticket task (``task_vectors.TYPE_NAMES``,
   with no case), or a task with no type that came through intake, is a hit.

**The order.** The exact hits come first. Then the similar and the lexical
hits take turns (:func:`interleave`): similar 1, lexical 1, similar 2, and so
on. No score floor applies, so a task with no vector yet still shows beside
the vector hits. A task that two layers find shows once, at its first place.

**D12, in SQL.** Each layer ANDs ``core.task_visibility_clause`` into its
WHERE, and so does the one statement that builds the answer
(:func:`hydrate_sql`). That statement puts the clause on the row that the
layer found, on each step of its pointer, and on the row that it returns. So
a hit that points at a hidden task gives no row, and no filter runs after the
fetch. A search by a task loads it with ``core.load_visible_task`` first, so a
hidden or unknown task is a 404.

**An outside agent sees no task in triage** (``external_agent_access.md``
§9.1, D11). For ``vis.agent``, each layer, each step of a pointer and the
row of the answer AND ``core.triage_exclusion_clause``, and a search by a
task in triage is a 404. A member keeps triage.

**The rules of a row.**

* A task in triage (a pending capture) is a hit for a member.
* A closed task (done or cancelled) is a hit, with its status.
* A merged task gives its target, once (``merged_into_task_id``). A capture
  that a person ruled a duplicate gives its original
  (``pm_intake.duplicate_of_task_id``), once. The walk follows these
  pointers at most :data:`MAX_HOPS` steps, so a duplicate of a duplicate
  gives the final original. A hidden step ends the walk.
* A walk that ends on an archived task gives no row: a declined capture, an
  archive, and a chain longer than :data:`MAX_HOPS`.
* A search by a task leaves out the task, its relatives
  (``search.relative_task_ids``: its parents, its subtasks and each linked
  task) and the task that it was merged into.
* ``reporters`` counts the task and each visible task whose pointers reach
  it within :data:`MAX_HOPS` steps, once each. So the duplicates of a task
  that a merge folded into it count too.
* The route clips ``q``, ``source`` and ``source_ref`` at :data:`QUERY_CHARS`,
  :data:`SOURCE_CHARS` and :data:`SOURCE_REF_CHARS`. A NUL byte raises
  ``ValueError``, and the route answers 422.

**The shape of a row:** ``task_id``, ``number``, ``title``, ``project``
(``{id, name}``), ``status`` (``{id, name, category}``), ``reporters``,
``match`` (``exact``, ``similar`` or ``lexical``) and ``score`` (0 to 1).

**No tenant text out.** A log line holds counts only. The org and the member
come from the caller's ``Visibility``, never from a request (R5). The function
opens no session: the caller passes its own.

Fences: ``tests/unit/test_similar_tasks.py`` and, R8 on a real database,
``tests/unit/test_similar_tasks_r8.py``.
"""

from __future__ import annotations

import asyncio
import math
import re
import uuid
from collections.abc import Sequence
from typing import Any

from acb_common import get_logger
from gateway.kb_index import embed as embed_door
from gateway.routes.projects import task_vectors
from gateway.routes.projects.core import (
    load_visible_task,
    task_visibility_clause,
    triage_exclusion_clause,
)
from gateway.routes.projects.filters import MAX_QUERY_WORDS, MIN_QUERY, text_match_clause
from gateway.routes.projects.flags import task_vectors_allowed
from sqlalchemy import text as sql

_log = get_logger("projects.similar")

#: The rows of an answer when the caller names no limit.
DEFAULT_LIMIT = 5

#: The most rows of one answer.
MAX_LIMIT = 20

#: Each layer reads this many times the limit. A merge, a relative and a task
#: that an earlier layer found each take a place, so a layer reads more.
OVERFETCH = 3

#: The most characters of a text search. The route clips a longer text. The
#: chat tool and the MCP tool hold a copy, pinned equal by
#: ``tests/unit/test_similar_tasks.py``.
QUERY_CHARS = 2000

#: The most characters of ``source`` and of ``source_ref``. The route clips a
#: longer value. The MCP tool holds a copy of each in its input schema.
SOURCE_CHARS = 100
SOURCE_REF_CHARS = 500

#: The most steps of a pointer: a merge, or a capture ruled a duplicate. A
#: merge points each older stub at the new target, so a real chain is short.
MAX_HOPS = 5

#: Seconds the embed of a text search may take. A paste is longer than a
#: search box query, so this is longer than ``kb_index.query``'s limit.
EMBED_TIMEOUT_S = 2.0

#: The words of the lexical layer: the first distinct ones, as the search box.
MAX_WORDS = MAX_QUERY_WORDS

#: The shortest word of the lexical layer, the trigram rule of the search box.
MIN_WORD = MIN_QUERY

#: The three matches, in the order of an answer.
MATCHES: tuple[str, ...] = ("exact", "similar", "lexical")

#: The keys of one row of an answer, in order.
ROW_KEYS: tuple[str, ...] = (
    "task_id", "number", "title", "project", "status", "reporters", "match", "score",
)

_WORD = re.compile(r"[^\W_]+")


# ── The words and the scores ────────────────────────────────────────────────


def lexical_words(raw: str | None) -> list[str]:
    """The words of the lexical layer: the first :data:`MAX_WORDS` distinct
    words of :data:`MIN_WORD` letters or more, in the order of the text.
    Punctuation never joins a word, so "leaks," finds "leaks"."""
    seen: dict[str, str] = {}
    for word in _WORD.findall(raw or ""):
        if len(word) >= MIN_WORD:
            seen.setdefault(word.lower(), word)
        if len(seen) >= MAX_WORDS:
            break
    return list(seen.values())


def min_held(words: Sequence[str]) -> int:
    """The words a lexical hit must hold: half of them, rounded up, and 1 at least."""
    return max(1, math.ceil(len(words) / 2))


def vector_score(distance: float) -> float:
    """The score of a cosine distance: ``1 - distance``, held to 0 to 1."""
    return round(min(1.0, max(0.0, 1.0 - float(distance))), 3)


# ── The vector of a text ────────────────────────────────────────────────────


async def query_vector(org: str | None, user: Any, words: str | None) -> list[float] | None:
    """The vector of *words* for a search by text, or None. Call it with no
    session open, BEFORE the session of the read.

    None, with no call of the door: for an outside agent (``user.agent``,
    AD-11), for an org that ``TASK_VECTORS_ORGS`` leaves out, and for no text.
    None too when the door fails, gives no usable vector, or takes more than
    :data:`EMBED_TIMEOUT_S`. The member of the call is the request's member,
    as each routed call reads it."""
    if user.agent is not None:
        return None
    if not task_vectors_allowed(org):
        return None
    clean = " ".join(str(words or "").split())
    if not clean:
        return None
    try:
        vectors = await asyncio.wait_for(
            embed_door.embed([clean], org=org, timeout=EMBED_TIMEOUT_S),
            timeout=EMBED_TIMEOUT_S,
        )
    except Exception as exc:  # a timeout is an answer: no similar layer
        _log.warning("projects.similar.embed_failed", error=type(exc).__name__)
        return None
    vector = vectors[0] if vectors else None
    if isinstance(vector, list | tuple) and len(vector) == embed_door.EMBED_DIMS:
        return [float(x) for x in vector]
    return None


# ── SQL ─────────────────────────────────────────────────────────────────────

_SEED_INTAKE_SQL = (
    "SELECT source, source_ref FROM pm_intake WHERE task_id = CAST(:tid AS uuid)"
)


def _agent_triage(vis: Any, alias: str) -> str:
    """For an outside agent, the triage exclusion of *alias*, else nothing.

    An agent sees no task parked in triage (``external_agent_access.md`` §9.1,
    D11). Strict ``vis.agent`` on purpose, as ``core.task_visibility_clause``:
    a stand-in without the field raises, so it never reads as a member."""
    if vis.agent is None:
        return ""
    return f"AND {triage_exclusion_clause(alias)} "


def exact_sql(vis: Any) -> str:
    """Layer 1: the captures with the same source and reference."""
    return (
        "SELECT i.task_id::text AS task_id "
        "FROM pm_intake i "
        "JOIN pm_tasks t ON t.id = i.task_id AND t.organization_id = i.organization_id "
        "WHERE i.organization_id = CAST(:vis_org AS uuid) "
        "AND lower(i.source) = lower(CAST(:source AS text)) "
        "AND i.source_ref = CAST(:source_ref AS text) "
        f"AND {task_visibility_clause(vis, 't')} "
        f"{_agent_triage(vis, 't')}"
        "AND NOT (i.task_id = ANY(CAST(:excluded AS uuid[]))) "
        "ORDER BY i.created_at, i.task_id "
        "LIMIT :n"
    )


def lexical_sql(vis: Any, words: Sequence[str]) -> str:
    """Layer 3: the tasks that hold most of *words*, through the arms of the
    search box. The type rule is in the WHERE, with the visibility clause."""
    from gateway.routes.projects.search import _partial_clauses

    held, any_word = _partial_clauses(list(words))
    return (
        f"SELECT t.id::text AS task_id, {held} AS held "
        "FROM pm_tasks t "
        "LEFT JOIN pm_task_types ty ON ty.id = t.type_id "
        f"WHERE {task_visibility_clause(vis, 't')} "
        f"{_agent_triage(vis, 't')}"
        "AND t.archived_at IS NULL "
        "AND (lower(btrim(ty.name)) = ANY(CAST(:types AS text[])) "
        "OR (t.type_id IS NULL AND EXISTS "
        "(SELECT 1 FROM pm_intake li WHERE li.task_id = t.id))) "
        "AND NOT (t.id = ANY(CAST(:excluded AS uuid[]))) "
        f"AND {any_word} "
        f"AND {held} >= :min_held "
        "ORDER BY held DESC, t.updated_at DESC, t.id "
        "LIMIT :n"
    )


#: The pointers of the org, read once for each statement. A merged task points
#: at its target. A capture that a person ruled a duplicate, and that no merge
#: moved, points at its original. The partial index of the merge
#: (``idx_pm_tasks_merged_into``) and ``idx_pm_intake_status`` serve the two
#: arms, so the scan reads the pointers and not the tasks.
_EDGES_SQL = (
    "edges (child, parent) AS ("
    "SELECT t.id, t.merged_into_task_id FROM pm_tasks t "
    "WHERE t.organization_id = CAST(:vis_org AS uuid) "
    "AND t.merged_into_task_id IS NOT NULL "
    "UNION ALL "
    "SELECT i.task_id, i.duplicate_of_task_id FROM pm_intake i "
    "JOIN pm_tasks t ON t.id = i.task_id "
    "WHERE i.organization_id = CAST(:vis_org AS uuid) AND i.status = 'duplicate' "
    "AND i.duplicate_of_task_id IS NOT NULL AND t.archived_at IS NOT NULL "
    "AND t.merged_into_task_id IS NULL)"
)


def hydrate_sql(vis: Any) -> str:
    """The one statement of the answer.

    For each id that a layer found (``r``), ``hop`` follows the pointers of
    :data:`_EDGES_SQL`, at most :data:`MAX_HOPS` steps. The visibility clause
    binds each step (``n``), so a hidden step ends the walk there. The last
    step is the task of the answer (``g``), and it must be live. ``rev`` walks
    the pointers back from ``g``, under the same clause (``c``), and
    ``reporters`` counts ``g`` and each task that it reaches, once."""
    return (
        f"WITH RECURSIVE {_EDGES_SQL}, "
        "hop (raw_id, id, depth) AS ("
        "SELECT r.id, r.id, 0 FROM pm_tasks r "
        "WHERE r.id = ANY(CAST(:ids AS uuid[])) "
        "AND r.organization_id = CAST(:vis_org AS uuid) "
        f"AND {task_visibility_clause(vis, 'r')} "
        f"{_agent_triage(vis, 'r')}"
        "UNION ALL "
        "SELECT h.raw_id, n.id, h.depth + 1 FROM hop h "
        "JOIN edges e ON e.child = h.id "
        "JOIN pm_tasks n ON n.id = e.parent "
        "WHERE h.depth < :max_hops "
        f"AND {task_visibility_clause(vis, 'n')} "
        f"{_agent_triage(vis, 'n')}"
        "), "
        "last (raw_id, id) AS ("
        "SELECT DISTINCT ON (raw_id) raw_id, id FROM hop ORDER BY raw_id, depth DESC), "
        "live (raw_id, id) AS ("
        "SELECT l.raw_id, l.id FROM last l "
        "JOIN pm_tasks g ON g.id = l.id "
        "WHERE g.archived_at IS NULL "
        f"AND {task_visibility_clause(vis, 'g')} "
        f"{_agent_triage(vis, 'g')}"
        "), "
        "rev (root, id, depth) AS ("
        "SELECT DISTINCT id, id, 0 FROM live "
        "UNION ALL "
        "SELECT v.root, c.id, v.depth + 1 FROM rev v "
        "JOIN edges e ON e.parent = v.id "
        "JOIN pm_tasks c ON c.id = e.child "
        "WHERE v.depth < :max_hops "
        f"AND {task_visibility_clause(vis, 'c')}"
        "), "
        "rep (root, reporters) AS ("
        "SELECT root, count(DISTINCT id) FROM rev GROUP BY root) "
        "SELECT lv.raw_id::text AS raw_id, t.id::text AS task_id, t.task_number, t.title, "
        "t.project_id::text AS project_id, p.name AS project_name, "
        "t.status_id::text AS status_id, s.name AS status_name, s.category, "
        "coalesce(rep.reporters, 1) AS reporters "
        "FROM live lv "
        "JOIN pm_tasks t ON t.id = lv.id "
        "JOIN pm_projects p ON p.id = t.project_id "
        "JOIN pm_task_statuses s ON s.id = t.status_id "
        "LEFT JOIN rep ON rep.root = t.id"
    )


def _row(found: Any, match: str, score: float) -> dict[str, Any]:
    return {
        "task_id": str(found.task_id),
        "number": int(found.task_number) if found.task_number is not None else None,
        "title": found.title,
        "project": {"id": str(found.project_id), "name": found.project_name},
        "status": {
            "id": str(found.status_id), "name": found.status_name,
            "category": found.category,
        },
        "reporters": int(found.reporters or 1),
        "match": match,
        "score": score,
    }


def _uuid(raw: str, name: str) -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (TypeError, ValueError):
        raise ValueError(f"{name} is not an id.") from None


def _clean(value: str | None, cap: int, name: str) -> str:
    """*value* trimmed and cut to *cap* characters. A NUL byte raises
    ``ValueError``, because Postgres text cannot hold it."""
    raw = str(value or "")
    if chr(0) in raw:
        raise ValueError(f"{name} holds a NUL byte.")
    return raw.strip()[:cap]


def interleave(first: Sequence[Any], second: Sequence[Any]) -> list[Any]:
    """``first[0], second[0], first[1], second[1], ...`` and then the rest of
    the longer one. So neither layer can fill the answer alone."""
    out: list[Any] = []
    for i in range(max(len(first), len(second))):
        if i < len(first):
            out.append(first[i])
        if i < len(second):
            out.append(second[i])
    return out


# ── The read ────────────────────────────────────────────────────────────────


async def find_similar_tasks(
    db: Any,
    vis: Any,
    *,
    text: str | None = None,
    task_id: str | None = None,
    source: str | None = None,
    source_ref: str | None = None,
    limit: int = DEFAULT_LIMIT,
    vector: Sequence[float] | None = None,
) -> list[dict[str, Any]]:
    """The tasks most like *text* or the task *task_id*, best first.

    Give *text* or *task_id*, not both. With *text*, *source* and
    *source_ref* are optional, and *vector* is the vector that
    :func:`query_vector` made with no session open. With *task_id*, the
    task's own intake row gives the source and the reference, and its stored
    vector serves the similar layer. *db* is the caller's tenant session and
    *vis* its ``core.resolve_visibility`` answer. Raises ``ValueError`` for a
    call that breaks these rules or holds a NUL byte, and the 404 of
    ``load_visible_task`` for a task that the member may not see. It never
    embeds a text itself."""
    words_text = _clean(text, QUERY_CHARS, "text")
    seed_ref = _clean(task_id, 64, "task_id")
    src = _clean(source, SOURCE_CHARS, "source")
    ref = _clean(source_ref, SOURCE_REF_CHARS, "source_ref")
    if bool(words_text) == bool(seed_ref):
        raise ValueError("Give text or task_id, and not both.")
    if seed_ref and (src or ref):
        raise ValueError("A search by task_id takes the source of its own capture.")
    cap = max(1, min(int(limit), MAX_LIMIT))
    if vis is None or not getattr(vis, "organization_id", None):
        return []

    seed_id: str | None = None
    excluded: set[str] = set()
    if seed_ref:
        seed_id, excluded, src, ref, words_text = await _seed(db, vis, seed_ref)
    excluded_ids = sorted(excluded)
    fetch = cap * OVERFETCH

    exact: list[tuple[str, str, float]] = []
    if src and ref:
        rows = (await db.execute(sql(exact_sql(vis)), {
            **vis.params, "source": src, "source_ref": ref,
            "excluded": excluded_ids, "n": fetch,
        })).fetchall()
        exact = [(str(r.task_id), "exact", 1.0) for r in rows]

    near: list[tuple[str, str, float]] = []
    if task_vectors_allowed(vis.organization_id):
        if seed_id is not None:
            vector = await task_vectors.stored_vector(db, vis, seed_id)
        if vector is not None:
            found = await task_vectors.nearest(
                db, vis, list(vector), limit=fetch, exclude_task_id=seed_id,
                # D11: an outside agent sees no task in triage.
                include_triage=vis.agent is None,
            )
            near = [(n.task_id, "similar", vector_score(n.distance)) for n in found]

    words = lexical_words(words_text)
    lexical: list[tuple[str, str, float]] = []
    if words:
        _clause, word_params = text_match_clause(" ".join(words))
        rows = (await db.execute(sql(lexical_sql(vis, words)), {
            **vis.params, **word_params, "types": list(task_vectors.TYPE_NAMES),
            "excluded": excluded_ids, "min_held": min_held(words), "n": fetch,
        })).fetchall()
        lexical = [(str(r.task_id), "lexical", round(int(r.held) / len(words), 3))
                   for r in rows]

    # The exact hits first. Then the two other layers take turns, so a task
    # with no vector yet still shows beside the vector hits.
    hits = exact + interleave(near, lexical)
    out = await _answer(db, vis, hits, excluded | ({seed_id} if seed_id else set()), cap)
    _log.info("projects.similar", exact=len(exact), similar=len(near),
              lexical=len(lexical), rows=len(out), by_task=seed_id is not None)
    return out


async def _seed(db: Any, vis: Any, raw: str) -> tuple[str, set[str], str, str, str]:
    """The seed of a search by a task: its id, the ids to leave out, the
    source and the reference of its capture, and its text. The 404 of
    ``load_visible_task`` for a task that the member may not see, and for an
    outside agent the same 404 for a task in triage (D11)."""
    from fastapi import HTTPException
    from gateway.routes.projects.search import relative_task_ids

    seed = await load_visible_task(db, vis, _uuid(raw, "task_id"))
    seed_id = str(seed.id)
    if vis.agent is not None:
        parked = (await db.execute(
            sql("SELECT 1 FROM pm_tasks t WHERE t.id = CAST(:tid AS uuid) "
                f"AND NOT {triage_exclusion_clause('t')}"),
            {"tid": seed_id},
        )).fetchone()
        if parked is not None:
            raise HTTPException(status_code=404, detail="Task not found")
    excluded = await relative_task_ids(db, seed_id)
    if getattr(seed, "merged_into_task_id", None) is not None:
        excluded.add(str(seed.merged_into_task_id))
    intake = (await db.execute(sql(_SEED_INTAKE_SQL), {"tid": seed_id})).fetchone()
    src = str(getattr(intake, "source", None) or "").strip()[:SOURCE_CHARS] if intake else ""
    ref = (str(getattr(intake, "source_ref", None) or "").strip()[:SOURCE_REF_CHARS]
           if intake else "")
    return seed_id, excluded, src, ref, f"{seed.title or ''}\n{seed.description or ''}"


async def _answer(db: Any, vis: Any, hits: Sequence[tuple[str, str, float]],
                  excluded: set[str], cap: int) -> list[dict[str, Any]]:
    """The rows of the answer: each hit through :func:`hydrate_sql`, in the
    order of the hits, once each, with no excluded task, at most *cap*."""
    if not hits:
        return []
    found = {
        r.raw_id: r for r in (await db.execute(sql(hydrate_sql(vis)), {
            **vis.params, "ids": sorted({h[0] for h in hits}), "max_hops": MAX_HOPS,
        })).fetchall()
    }
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_id, match, score in hits:
        row = found.get(raw_id)
        if row is None or row.task_id in seen or row.task_id in excluded:
            continue
        seen.add(row.task_id)
        out.append(_row(row, match, score))
        if len(out) >= cap:
            break
    return out


__all__ = [
    "DEFAULT_LIMIT",
    "EMBED_TIMEOUT_S",
    "MATCHES",
    "MAX_HOPS",
    "MAX_LIMIT",
    "MAX_WORDS",
    "MIN_WORD",
    "OVERFETCH",
    "QUERY_CHARS",
    "ROW_KEYS",
    "SOURCE_CHARS",
    "SOURCE_REF_CHARS",
    "exact_sql",
    "find_similar_tasks",
    "hydrate_sql",
    "interleave",
    "lexical_sql",
    "lexical_words",
    "min_held",
    "query_vector",
    "vector_score",
]
