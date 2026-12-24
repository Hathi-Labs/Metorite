"""Similar tasks: the company read and the own-lens read (SF-2, SF-2b).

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
* ``reporters`` is ``relations.report_counts``, the one count (SF-4b): the
  task, and each task that its reader can open whose merge, duplicate ruling
  or ``duplicates`` link reaches it within 5 steps, once each. A link joins
  the count only. The walk to the task of the answer never follows a link.
* The route clips ``q``, ``source`` and ``source_ref`` at :data:`QUERY_CHARS`,
  :data:`SOURCE_CHARS` and :data:`SOURCE_REF_CHARS`. A NUL byte raises
  ``ValueError``, and the route answers 422.

**The shape of a row:** ``task_id``, ``number``, ``title``, ``project``
(``{id, name}``), ``status`` (``{id, name, category}``), ``reporters``,
``match`` (``exact``, ``similar`` or ``lexical``) and ``score`` (0 to 1).

**No tenant text out.** A log line holds counts only. The org and the member
come from the caller's ``Visibility``, never from a request (R5). The function
opens no session: the caller passes its own.

**The member's own lens (SF-2b, task 4381).** :func:`find_my_similar_tasks`
is the second read of this module. The email capture of
``routes/tasks/capture_email.py`` calls it for its "you may already have
this" list. It reads the member's own open tasks through ``item_source()``:
the same email thread first, then a title overlap (:func:`title_overlap`).
It has no flag, no layer of :func:`find_similar_tasks` and no embed call.
Fence: ``tests/unit/test_capture_email_similar_parity.py``.

**The projects of like tasks (WS-64 PF-2, task 6577).**
:func:`tasks_that_share_words` is the third read of this module. The guess
(``guess.py``) reads it to find where work like a typed text already sits. It
reads tasks of ALL types, by their titles only, and it answers ids and shared
words, never a title. It has no vector and no embed call. ⚠️ It ANDs
``core.company_home_clause`` on the project of the task too, because an
assignee sees a task in a project that is closed to them. Fence, R8:
``tests/unit/test_projects_guess_r8.py``.

Fences: ``tests/unit/test_similar_tasks.py`` and, R8 on a real database,
``tests/unit/test_similar_tasks_r8.py``.
"""

from __future__ import annotations

import asyncio
import math
import re
import unicodedata
import uuid
from collections.abc import Collection, Sequence
from typing import Any, NamedTuple

from acb_common import get_logger
from gateway.kb_index import embed as embed_door
from gateway.routes.projects import task_vectors
from gateway.routes.projects.core import (
    company_home_clause,
    load_visible_task,
    task_visibility_clause,
    triage_exclusion_clause,
)
from gateway.routes.projects.filters import (
    MAX_QUERY_WORDS,
    MIN_QUERY,
    like_escape,
    text_match_clause,
)
from gateway.routes.projects.flags import task_vectors_allowed
from gateway.routes.projects.relations import POINTER_EDGES_SQL, report_counts

# The direction of ``item_lens.py``: projects imports tasks at module scope.
# The tasks package imports this module only inside a function.
from gateway.routes.tasks.core import _row_to_item
from gateway.routes.tasks.item_source import item_source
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


#: The pointers of the org, read once for each statement: the merges and the
#: duplicate rulings of ``relations.POINTER_EDGES_SQL``. No ``duplicates``
#: link: a link joins the report count, never the walk to an answer.
#: ``MATERIALIZED``: ``hop`` is now the one reader of ``edges``. Before SF-4b,
#: ``rev`` read it too, so Postgres materialized it once. This keeps that
#: plan, and Postgres does not fold the scan into each step of ``hop``.
_EDGES_SQL = f"edges (child, parent) AS MATERIALIZED ({POINTER_EDGES_SQL})"


def hydrate_sql(vis: Any) -> str:
    """The one statement of the answer.

    For each id that a layer found (``r``), ``hop`` follows the pointers of
    :data:`_EDGES_SQL`, at most :data:`MAX_HOPS` steps. The visibility clause
    binds each step (``n``), so a hidden step ends the walk there. The last
    step is the task of the answer (``g``), and it must be live. The count of
    reporters is not here: :func:`_answer` reads ``relations.report_counts``."""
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
        ") "
        "SELECT lv.raw_id::text AS raw_id, t.id::text AS task_id, t.task_number, t.title, "
        "t.project_id::text AS project_id, p.name AS project_name, "
        "t.status_id::text AS status_id, s.name AS status_name, s.category "
        "FROM live lv "
        "JOIN pm_tasks t ON t.id = lv.id "
        "JOIN pm_projects p ON p.id = t.project_id "
        "JOIN pm_task_statuses s ON s.id = t.status_id"
    )


def _row(found: Any, match: str, score: float, reporters: int = 1) -> dict[str, Any]:
    return {
        "task_id": str(found.task_id),
        "number": int(found.task_number) if found.task_number is not None else None,
        "title": found.title,
        "project": {"id": str(found.project_id), "name": found.project_name},
        "status": {
            "id": str(found.status_id), "name": found.status_name,
            "category": found.category,
        },
        "reporters": int(reporters or 1),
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
    exact_only: bool = False,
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
    embeds a text itself. *exact_only* runs only the exact layer: the
    triage verdict probes the source key with it before it spends an embed
    call (SF-3d)."""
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
    if not exact_only and task_vectors_allowed(vis.organization_id):
        if seed_id is not None:
            vector = await task_vectors.stored_vector(db, vis, seed_id)
        if vector is not None:
            found = await task_vectors.nearest(
                db, vis, list(vector), limit=fetch, exclude_task_id=seed_id,
                # D11: an outside agent sees no task in triage.
                include_triage=vis.agent is None,
            )
            near = [(n.task_id, "similar", vector_score(n.distance)) for n in found]

    words = [] if exact_only else lexical_words(words_text)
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
    order of the hits, once each, with no excluded task, at most *cap*. Then
    ``reporters`` of each row, from ``relations.report_counts`` in one read."""
    if not hits:
        return []
    found = {
        r.raw_id: r for r in (await db.execute(sql(hydrate_sql(vis)), {
            **vis.params, "ids": sorted({h[0] for h in hits}), "max_hops": MAX_HOPS,
        })).fetchall()
    }
    picked: list[tuple[Any, str, float]] = []
    seen: set[str] = set()
    for raw_id, match, score in hits:
        row = found.get(raw_id)
        if row is None or row.task_id in seen or row.task_id in excluded:
            continue
        seen.add(row.task_id)
        picked.append((row, match, score))
        if len(picked) >= cap:
            break
    if not picked:
        return []
    counts = await report_counts(db, vis, [row.task_id for row, _m, _s in picked])
    return [_row(row, match, score, counts.get(str(row.task_id), 1))
            for row, match, score in picked]


# ── The member's own lens: the email capture (SF-2b, task 4381) ─────────────
#
# The capture preview and the reply-commitment detect route of
# ``routes/tasks/capture_email.py`` show "you may already have this". That
# list reads the member's OWN lens through the one task seam
# (``item_source()``), never the company. It is live with no flag: the flag
# ``SIMILAR_TASKS_ORGS`` gates the route of :func:`find_similar_tasks`, and
# not this list. It makes no embed call and sends no SQL of its own.
#
# The title score is a word overlap of two titles (Jaccard), in Python. It
# is no match of a name, so ``acb_common.name_match`` does not own it, and
# this module calls no ``pg_trgm``.

#: The most rows of each part of the list: the thread hits, then the title hits.
MINE_MAX = 4

#: The open tasks of the member that the title part reads, newest first.
MINE_OPEN_SCAN = 400

#: The least word overlap of a title hit.
MINE_TITLE_THRESHOLD = 0.5

#: The two reasons of a row, in the order of the list. The UI reads them.
MINE_REASONS: tuple[str, ...] = ("same-thread", "similar-title")

#: The keys of one row: the fields of ``capture_email.SimilarTaskModel``.
MINE_KEYS: tuple[str, ...] = ("id", "title", "disposition", "reason", "score")

#: The filler words that a title of a capture holds, such as "Email from X:".
_TITLE_STOPWORDS = frozenset({
    "the", "a", "an", "to", "for", "of", "and", "or", "on", "in", "with",
    "re", "fwd", "fw", "please", "pls", "email", "from", "about", "your",
    "our", "my", "this", "that", "is", "are", "be", "get", "need", "needs",
})


def title_words(raw: str | None) -> set[str]:
    """The words of a title for :func:`title_overlap`: lower case, 3 letters
    or more, with no filler word."""
    words = re.findall(r"[a-z0-9]+", (raw or "").lower())
    return {w for w in words if len(w) > 2 and w not in _TITLE_STOPWORDS}


def title_overlap(a: str | None, b: str | None) -> float:
    """The Jaccard overlap of the words of two titles, from 0 to 1. A title
    with no word gives 0. So "Approve vendor quote" and "Review the vendor
    quote" are near, and two "Email from X:" titles are not."""
    left, right = title_words(a), title_words(b)
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


async def find_my_similar_tasks(
    db: Any, uid: str, *, thread_id: str, exclude_email_id: str, title: str,
) -> list[dict[str, Any]]:
    """The member's OPEN tasks that the email capture may already hold.

    First the tasks captured from the same email thread (``pm_tasks.origin``),
    other than the task of *exclude_email_id*, at most :data:`MINE_MAX`, in
    the order of the seam, score 1.0. An empty *thread_id* skips that part.
    Then the open tasks that the first part did not give and whose title
    overlaps *title* by :data:`MINE_TITLE_THRESHOLD` or more, the best first,
    at most :data:`MINE_MAX`, score rounded to 2 places. So one task shows
    once. The second part does not exclude the task of *exclude_email_id*.
    Each row holds :data:`MINE_KEYS`.

    The rows come from ``item_source()`` only, as the member *uid* sees them.
    The caller holds the session."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    src = item_source()
    if thread_id:
        rows = await src.items_by_origin(
            db, uid, "thread_id", str(thread_id),
            exclude_email_id=str(exclude_email_id), limit=MINE_MAX)
        for r in rows:
            item = _row_to_item(r)
            seen.add(item.id)
            out.append({"id": item.id, "title": item.title,
                        "disposition": item.disposition,
                        "reason": MINE_REASONS[0], "score": 1.0})

    # Capture is a rare act, so a scan of the open titles in Python is cheap.
    rows = await src.open_items(db, uid, MINE_OPEN_SCAN)
    scored: list[tuple[float, Any]] = []
    for r in rows:
        if str(r.id) in seen:
            continue
        score = title_overlap(title, r.title or "")
        if score >= MINE_TITLE_THRESHOLD:
            scored.append((score, r))
    scored.sort(key=lambda s: s[0], reverse=True)
    for score, r in scored[:MINE_MAX]:
        out.append({"id": str(r.id), "title": r.title or "",
                    "disposition": r.disposition,
                    "reason": MINE_REASONS[1], "score": round(score, 2)})
    return out


# ── The projects of like tasks (WS-64 PF-2, task 6577) ──────────────────────

#: The most like tasks that one guess reads, the most shared words first.
SHARED_MAX = 20


class SharedTask(NamedTuple):
    """One like task: its project, and the words of the text that its title
    holds, as places in the word list of the caller."""

    project_id: str
    held: tuple[int, ...]


#: The two marks that join letters inside a word of Hindi or Persian.
_JOINERS = "\u200c\u200d"


def word_spans(raw: str) -> list[tuple[int, int]]:
    """The start and the end of each word of *raw*, in any script.

    ``_WORD`` ends a word at a vowel sign, because a combining mark is no
    letter. It cuts the Hindi word for "work" into two single letters. Here a
    mark after a letter stays in the word. ``lexical_words`` keeps ``_WORD``,
    so ``find_similar_tasks`` gives the answers of before."""
    if raw.isascii():
        return [found.span() for found in _WORD.finditer(raw)]  # no mark is ASCII
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for i, ch in enumerate(raw):
        if ch.isalnum():
            start = i if start is None else start
        elif start is not None and not (
                unicodedata.category(ch).startswith("M") or ch in _JOINERS):
            spans.append((start, i))
            start = None
    if start is not None:
        spans.append((start, len(raw)))
    return spans


def telling_words(raw: str | None) -> list[str]:
    """The words of a guess: the first :data:`MAX_WORDS` distinct words of
    :data:`MIN_WORD` characters or more, with no filler word of a title."""
    seen: dict[str, str] = {}
    for start, end in word_spans(raw or ""):
        word = (raw or "")[start:end]
        if len(word) >= MIN_WORD and word.lower() not in _TITLE_STOPWORDS:
            seen.setdefault(word.lower(), word)
        if len(seen) >= MAX_WORDS:
            break
    return list(seen.values())


def shared_words_sql(vis: Any, count: int) -> str:
    """The tasks whose title holds most of *count* words, best first.

    The title only: a long description holds nearly any word, and a scan of
    each description took ten times as long. Row level security keeps the
    trigram index out of the plan, so the read scans each title that the member
    can reach. ``titles`` therefore folds a title once, and not once for each
    word.

    The clause of the PROJECT is in the WHERE, so a task of a closed project
    takes no place of the ``LIMIT``."""
    holds = ", ".join(f"title LIKE lower(CAST(:g_w{i} AS text))" for i in range(count))
    held = "cardinality(array_positions(holds, true))"
    return (
        "WITH titles AS MATERIALIZED ("
        "SELECT t.id, t.project_id, t.updated_at, lower(t.title) AS title "
        "FROM pm_tasks t "
        f"WHERE {task_visibility_clause(vis, 't')} "
        f"AND {company_home_clause(vis, 't.project_id')} "
        f"{_agent_triage(vis, 't')}"
        "AND t.archived_at IS NULL "
        "AND NOT (t.id = ANY(CAST(:excluded AS uuid[])))"
        "), hits AS MATERIALIZED ("
        f"SELECT id, project_id, updated_at, ARRAY[{holds}] AS holds FROM titles"
        ") "
        "SELECT project_id::text AS project_id, holds FROM hits "
        f"WHERE {held} >= :min_held "
        f"ORDER BY {held} DESC, updated_at DESC, id "
        "LIMIT :n"
    )


async def tasks_that_share_words(
    db: Any, vis: Any, words: Sequence[str], *, exclude_task_ids: Collection[str] = (),
) -> list[SharedTask]:
    """The tasks of any type that hold at least half of *words* in the title,
    each in a company project that the member may add a task to.

    *words* is :func:`telling_words` of the text. *exclude_task_ids* leaves
    out tasks, so the eval never finds the task that it asks about. A closed
    task counts, and an archived one does not."""
    if not words:
        return []
    rows = (await db.execute(sql(shared_words_sql(vis, len(words))), {
        **vis.params,
        **{f"g_w{i}": f"%{like_escape(word)}%" for i, word in enumerate(words)},
        "excluded": [str(t) for t in exclude_task_ids],
        "min_held": min_held(words), "n": SHARED_MAX,
    })).fetchall()
    return [SharedTask(str(r.project_id), tuple(i for i, on in enumerate(r.holds) if on))
            for r in rows]


__all__ = [
    "DEFAULT_LIMIT",
    "EMBED_TIMEOUT_S",
    "MATCHES",
    "MAX_HOPS",
    "MAX_LIMIT",
    "MAX_WORDS",
    "MINE_KEYS",
    "MINE_MAX",
    "MINE_OPEN_SCAN",
    "MINE_REASONS",
    "MINE_TITLE_THRESHOLD",
    "MIN_WORD",
    "OVERFETCH",
    "QUERY_CHARS",
    "ROW_KEYS",
    "SHARED_MAX",
    "SOURCE_CHARS",
    "SOURCE_REF_CHARS",
    "SharedTask",
    "exact_sql",
    "find_my_similar_tasks",
    "find_similar_tasks",
    "hydrate_sql",
    "interleave",
    "lexical_sql",
    "lexical_words",
    "min_held",
    "query_vector",
    "shared_words_sql",
    "tasks_that_share_words",
    "telling_words",
    "title_overlap",
    "title_words",
    "vector_score",
    "word_spans",
]
