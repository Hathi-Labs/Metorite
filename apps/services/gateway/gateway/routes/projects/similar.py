"""Similar tasks: one read in three layers (WS-SF SF-2, task 4308).

Spec: ``project-docs/specs/software_factory.md`` §3.2.

:func:`find_similar_tasks` answers "is this report a known task?". The route
``GET /projects/search/similar`` (``search.py``), the chat tool and the MCP
tool ``find_similar_tasks`` read it, and SF-3 (the triage verdict) builds on
it. It writes nothing.

**The three layers, best first.**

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

A task that two layers find shows once, in its best layer.

**D12, in SQL.** Each layer ANDs ``core.task_visibility_clause`` into its
WHERE, and so does the one statement that builds the answer
(:func:`hydrate_sql`). That statement puts the clause on the row that the
layer found, on each step of its pointer, and on the row that it returns. So
a hit that points at a hidden task gives no row, and no filter runs after the
fetch. A search by a task loads it with ``core.load_visible_task`` first, so a
hidden or unknown task is a 404.

**The rules of a row.**

* A task in triage (a pending capture) is a hit.
* A closed task (done or cancelled) is a hit, with its status.
* A merged task gives its target, once (``merged_into_task_id``). A capture
  that a person ruled a duplicate gives its original
  (``pm_intake.duplicate_of_task_id``), once. Each pointer takes one more
  step through a merge, because a merge points each older stub at the new
  target.
* Any other archived task gives no row: a declined capture, and an archive.
* A search by a task leaves out the task, its relatives
  (``search.relative_task_ids``: its parents, its subtasks and each linked
  task) and the task that it was merged into.
* ``reporters`` is 1, plus each visible capture that a person ruled a
  duplicate of the task, plus each visible task merged into it. A task that is
  both counts once.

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
from gateway.routes.projects.core import load_visible_task, task_visibility_clause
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


def similarity(distance: float) -> float:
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


def hydrate_sql(vis: Any) -> str:
    """The one statement of the answer. For each id that a layer found
    (``r``), it takes one step through a merge or a duplicate ruling (``f``)
    and one more through a merge (``g``). The visibility clause binds each of
    the three, and ``g`` is the row of the answer. ``reporters`` counts the
    visible duplicate captures and the visible merged tasks of ``g``."""
    return (
        "SELECT r.id::text AS raw_id, g.id::text AS task_id, g.task_number, g.title, "
        "g.project_id::text AS project_id, p.name AS project_name, "
        "g.status_id::text AS status_id, s.name AS status_name, s.category, "
        "1 + (SELECT count(*) FROM ("
        "SELECT dt.id FROM pm_intake d JOIN pm_tasks dt ON dt.id = d.task_id "
        "WHERE d.duplicate_of_task_id = g.id AND dt.id <> g.id "
        f"AND {task_visibility_clause(vis, 'dt')} "
        "UNION "
        "SELECT mt.id FROM pm_tasks mt WHERE mt.merged_into_task_id = g.id "
        f"AND {task_visibility_clause(vis, 'mt')}"
        ") rep) AS reporters "
        "FROM pm_tasks r "
        "LEFT JOIN pm_intake ri ON ri.task_id = r.id AND ri.status = 'duplicate' "
        "AND r.archived_at IS NOT NULL "
        "JOIN pm_tasks f ON f.id = COALESCE(r.merged_into_task_id, ri.duplicate_of_task_id, r.id) "
        "JOIN pm_tasks g ON g.id = COALESCE(f.merged_into_task_id, f.id) "
        "JOIN pm_projects p ON p.id = g.project_id "
        "JOIN pm_task_statuses s ON s.id = g.status_id "
        "WHERE r.id = ANY(CAST(:ids AS uuid[])) "
        "AND r.organization_id = CAST(:vis_org AS uuid) "
        f"AND {task_visibility_clause(vis, 'r')} "
        f"AND {task_visibility_clause(vis, 'f')} "
        f"AND {task_visibility_clause(vis, 'g')} "
        "AND g.archived_at IS NULL"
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
    call that breaks these rules, and the 404 of ``load_visible_task`` for a
    task that the member may not see. It never embeds a text itself."""
    words_text = (text or "").strip()
    seed_ref = (str(task_id).strip() if task_id is not None else "")
    if bool(words_text) == bool(seed_ref):
        raise ValueError("Give text or task_id, and not both.")
    if seed_ref and ((source or "").strip() or (source_ref or "").strip()):
        raise ValueError("A search by task_id takes the source of its own capture.")
    cap = max(1, min(int(limit), MAX_LIMIT))
    if vis is None or not getattr(vis, "organization_id", None):
        return []

    seed_id: str | None = None
    excluded: set[str] = set()
    src, ref = (source or "").strip(), (source_ref or "").strip()
    if seed_ref:
        seed_id, excluded, src, ref, words_text = await _seed(db, vis, seed_ref)
    excluded_ids = sorted(excluded)
    fetch = cap * OVERFETCH
    hits: list[tuple[str, str, float]] = []

    if src and ref:
        rows = (await db.execute(sql(exact_sql(vis)), {
            **vis.params, "source": src, "source_ref": ref,
            "excluded": excluded_ids, "n": fetch,
        })).fetchall()
        hits.extend((str(r.task_id), "exact", 1.0) for r in rows)
    exact_count = len(hits)

    similar_count = 0
    if task_vectors_allowed(vis.organization_id):
        if seed_id is not None:
            vector = await task_vectors.stored_vector(db, vis, seed_id)
        if vector is not None:
            near = await task_vectors.nearest(
                db, vis, list(vector), limit=fetch, exclude_task_id=seed_id,
                include_triage=True,
            )
            hits.extend((n.task_id, "similar", similarity(n.distance)) for n in near)
            similar_count = len(near)

    words = lexical_words(words_text)
    lexical_count = 0
    if words:
        _clause, word_params = text_match_clause(" ".join(words))
        rows = (await db.execute(sql(lexical_sql(vis, words)), {
            **vis.params, **word_params, "types": list(task_vectors.TYPE_NAMES),
            "excluded": excluded_ids, "min_held": min_held(words), "n": fetch,
        })).fetchall()
        hits.extend((str(r.task_id), "lexical", round(int(r.held) / len(words), 3))
                    for r in rows)
        lexical_count = len(rows)

    out = await _answer(db, vis, hits, excluded | ({seed_id} if seed_id else set()), cap)
    _log.info("projects.similar", exact=exact_count, similar=similar_count,
              lexical=lexical_count, rows=len(out), by_task=seed_id is not None)
    return out


async def _seed(db: Any, vis: Any, raw: str) -> tuple[str, set[str], str, str, str]:
    """The seed of a search by a task: its id, the ids to leave out, the
    source and the reference of its capture, and its text. The 404 of
    ``load_visible_task`` for a task that the member may not see."""
    from gateway.routes.projects.search import relative_task_ids

    seed = await load_visible_task(db, vis, _uuid(raw, "task_id"))
    seed_id = str(seed.id)
    excluded = await relative_task_ids(db, seed_id)
    if getattr(seed, "merged_into_task_id", None) is not None:
        excluded.add(str(seed.merged_into_task_id))
    intake = (await db.execute(sql(_SEED_INTAKE_SQL), {"tid": seed_id})).fetchone()
    src = str(getattr(intake, "source", None) or "").strip() if intake else ""
    ref = str(getattr(intake, "source_ref", None) or "").strip() if intake else ""
    return seed_id, excluded, src, ref, f"{seed.title or ''}\n{seed.description or ''}"


async def _answer(db: Any, vis: Any, hits: Sequence[tuple[str, str, float]],
                  excluded: set[str], cap: int) -> list[dict[str, Any]]:
    """The rows of the answer: each hit through :func:`hydrate_sql`, in the
    order of the hits, once each, with no excluded task, at most *cap*."""
    if not hits:
        return []
    found = {
        r.raw_id: r for r in (await db.execute(sql(hydrate_sql(vis)), {
            **vis.params, "ids": sorted({h[0] for h in hits}),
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
    "MAX_LIMIT",
    "MAX_WORDS",
    "MIN_WORD",
    "OVERFETCH",
    "QUERY_CHARS",
    "ROW_KEYS",
    "exact_sql",
    "find_similar_tasks",
    "hydrate_sql",
    "lexical_sql",
    "lexical_words",
    "min_held",
    "query_vector",
    "similarity",
]
