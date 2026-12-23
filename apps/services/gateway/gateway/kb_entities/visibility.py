"""Strict visibility of what exists: the one rule home (KG-31, D236.2).

Spec: ``project-docs/specs/knowledge_graph.md`` §13.5 and the KG-31 row of
§9. Owner decision D236.2 (``work_plan.md`` §3): a name, an alias or a merge
reason that comes from a record the member cannot open never shows.
Existence is data.

**An entity** (:func:`visible_entities`). A member sees an entity only when
the member can open its owner row. The read composes
``registry.get_entity``, so the owner rule of each type
(``registry.owner_rules``, ``knowledge_curation.md`` §6.4) decides, and this
module copies no owner rule. A missing id in the answer means hidden.

**An alias** (:func:`shown_aliases`, :func:`alias_shown_sql`).
``kb_entities.aliases`` holds no source for each alias, so the writer
decides the rule:

* an alias of a :data:`SWEEP_ALIAS_TABLE` entity never shows, and ``q``
  never matches it. No code writes such an alias now. Until KG-31b the KG-5
  sweep wrote a mail host there, from mail that the member may not open.
  KG-31b deleted that writer, and its migration cleared the stored aliases.
  The rule stays because it fails closed: an alias that a stale sweep writes
  again, between that migration and the restart, still never shows. The
  fence ``test_no_code_writes_an_alias_of_a_company_entity`` keeps the
  writer gone;
* every other alias was typed by a member (``ensure_entity`` through
  ``POST /knowledge/entities``, under the space rule), or set by an operator.
  It shows with its entity.

No member can type an alias on a ``crm_companies`` entity, so this hides no
typed alias. The next writer of a third kind of alias first adds a source
column for each alias (§13.5).

**A link** (:func:`visible_links`, :func:`shown_links`). A member sees a
link only when the member can open both ends, through the ``open`` of each
source of ``retrieval/sources.REGISTRY``. Every AMBIGUOUS row and every
removed row drops. ``retrieval/company._related_step``, the related step of
company search and of the card of ``resolve_name``, calls
:func:`shown_links` as a second check, with the refs that the step opened
already. ``routes/knowledge/graph_review.py`` (KG-23a) calls :func:`open_refs`
on every end of a candidate set. :func:`visible_links` has no production
caller until KG-8 and KG-22.

**The readers.** ``tests/unit/test_kg_entity_visibility.py`` fails when a
new module reads ``kb_entities.aliases`` or ``kb_links`` outside the listed
readers. The R8 suite is ``tests/unit/test_kg_entity_visibility_r8.py``.

This module imports the registry and the retrieval seam at call time, so the
registry can import it at load time with no cycle.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Any

from acb_auth import UserContext

__all__ = [
    "AMBIGUOUS",
    "MAX_ENTITIES",
    "SWEEP_ALIAS_TABLE",
    "alias_shown",
    "alias_shown_sql",
    "evidence_of",
    "link_ends",
    "open_hits",
    "open_refs",
    "shown_aliases",
    "shown_links",
    "visible_entities",
    "visible_links",
]

#: The owner table whose entity aliases never show. Until KG-31b the sweep
#: wrote a mail host there. No code writes one now, and the rule fails closed.
SWEEP_ALIAS_TABLE = "crm_companies"

#: The provenance of a row that one identifier gave to two candidates or
#: more. It never shows (§4.2, §13.5).
AMBIGUOUS = "AMBIGUOUS"

#: The most ids that one call of :func:`visible_entities` reads.
MAX_ENTITIES = 200


# ── The alias rule ──────────────────────────────────────────────────────────

def alias_shown(ref_table: Any, alias: Any) -> bool:
    """True when a member may see *alias* on an entity of *ref_table*.

    Every alias of a :data:`SWEEP_ALIAS_TABLE` entity hides, whatever its
    shape. No code writes one now, so the rule fails closed.
    """
    if not isinstance(alias, str):
        return False
    return ref_table != SWEEP_ALIAS_TABLE


def shown_aliases(ref_table: Any, aliases: Iterable[Any] | None) -> list[str]:
    """The aliases of one entity that a member may see, in their order."""
    return [a for a in aliases or [] if alias_shown(ref_table, a)]


def alias_shown_sql(ref_table: str, alias: str) -> str:
    """The SQL twin of :func:`alias_shown`, for the ``q`` match.

    *ref_table* and *alias* are code expressions, never input. It matches
    :func:`alias_shown`: an alias of a :data:`SWEEP_ALIAS_TABLE` entity never
    matches, and an entity with no ``ref_table`` keeps its typed aliases.
    *alias* stays in the signature so each caller names the alias it guards.
    """
    del alias  # the rule reads the table only
    return f"({ref_table} IS DISTINCT FROM '{SWEEP_ALIAS_TABLE}')"


# ── The entity rule ─────────────────────────────────────────────────────────

async def visible_entities(
    db: Any, user: UserContext, entity_ids: Iterable[Any],
) -> dict[str, dict[str, Any]]:
    """The entities of *entity_ids* that *user* sees, by id, each with its
    shown aliases only.

    Each id reads through ``registry.get_entity``: the owner rule of its type
    decides, in the caller's session. An id of another org, an id whose owner
    row the member cannot open and a bad id are missing from the answer. At
    most :data:`MAX_ENTITIES` ids are read.
    """
    from gateway.kb_entities import registry
    from gateway.routes.knowledge import core

    wanted = list(dict.fromkeys(
        eid for raw in entity_ids if (eid := core.parse_id(raw)) is not None))
    out: dict[str, dict[str, Any]] = {}
    for eid in wanted[:MAX_ENTITIES]:
        row = await registry.get_entity(db, user, eid)
        if row is None or row.get("id") is None:
            continue
        out[row["id"]] = {**row, "aliases": shown_aliases(row["ref_table"], row["aliases"])}
    return out


# ── The link rule ───────────────────────────────────────────────────────────

def link_ends(link: Any) -> tuple[str, str, str, bool] | None:
    """``(ref, other ref, provenance, removed)`` of one link, or None.

    A link is a ``graph.Edge`` (``source_*`` and ``target_*``) or a
    ``graph.Neighbour`` (``node_*``, ``kind`` and ``id``). Any other shape
    gives None, and the caller drops it.
    """
    provenance = str(getattr(link, "provenance", "") or "")
    removed = bool(getattr(link, "removed", False))
    if hasattr(link, "source_kind") and hasattr(link, "target_kind"):
        ends = (f"{link.source_kind}:{link.source_id}", f"{link.target_kind}:{link.target_id}")
    elif hasattr(link, "node_kind") and hasattr(link, "kind"):
        ends = (f"{link.node_kind}:{link.node_id}", f"{link.kind}:{link.id}")
    else:
        return None
    return ends[0], ends[1], provenance, removed


def _usable(ends: tuple[str, str, str, bool] | None) -> bool:
    from acb_common.edge_vocabulary import PROVENANCES

    return (ends is not None and not ends[3] and ends[2] in PROVENANCES
            and ends[2] != AMBIGUOUS)


def _names_other(link: Any, a: str, b: str, evidence: Mapping[str, Collection[str]]) -> bool:
    """BRAIN-7. False for a link of :data:`LIVE_EVIDENCE` whose source record,
    as the member reads it, does not name the other end now. True for each
    other link. A record with no evidence gives False, so it fails closed."""
    from acb_common.edge_vocabulary import LIVE_EVIDENCE, RELATIONS

    relation = str(getattr(link, "relation", "") or "")
    if relation not in LIVE_EVIDENCE:
        return True
    sources = RELATIONS[relation].sources
    return any(b_ in evidence.get(a_, ()) for a_, b_ in ((a, b), (b, a))
               if a_.partition(":")[0] in sources)


def evidence_of(hits: Iterable[Any]) -> dict[str, Collection[str]]:
    """The refs that each opened record names as the member reads it
    (``Hit.names``), by the ref of the record. Pure."""
    return {f"{h.kind}:{h.id}": h.names for h in hits if getattr(h, "names", None)}


def shown_links(links: Iterable[Any], opened: Iterable[str],
                evidence: Mapping[str, Collection[str]] | None = None) -> list[Any]:
    """The links of *links* whose two ends are both in *opened*. Pure.

    BRAIN-7: a ``studio_relation`` link also needs its source record to name
    the other end in *evidence* (:func:`evidence_of`). A field that the row
    rules hide, a field that the installed version does not declare and a
    relation that changed after the sweep then show no link.

    *opened* holds the refs (``<kind>:<id>``) that the member opened through
    the ``open`` of a source. Every AMBIGUOUS row, every removed row and every
    row of an unknown provenance drops. The order stays.
    """
    seen = set(opened)
    out: list[Any] = []
    for link in links:
        ends = link_ends(link)
        if _usable(ends) and ends is not None and ends[0] in seen and ends[1] in seen \
                and _names_other(link, ends[0], ends[1], evidence or {}):
            out.append(link)
    return out


async def open_refs(
    user: UserContext, refs: Iterable[str], *, strict: bool = False,
) -> set[str]:
    """The refs of *refs* that *user* can open (:func:`open_hits`)."""
    return {f"{h.kind}:{h.id}" for h in await open_hits(user, refs, strict=strict)}


async def open_hits(
    user: UserContext, refs: Iterable[str], *, strict: bool = False,
) -> list[Any]:
    """The hits of *refs* that *user* can open, through the ``open`` of each
    source of ``retrieval/sources.REGISTRY``. A source that fails gives
    nothing, so it fails closed.

    With *strict*, a source that fails raises its error again. Use it when a
    missing ref changes a number: "the member may not open it" and "the check
    failed" are then two answers. A refusal of the member never raises."""
    from gateway.retrieval import sources

    asked = list(dict.fromkeys(str(r) for r in refs if str(r or "")))
    out: list[Any] = []
    for source in sources.REGISTRY.values():
        mine = [r for r in asked if r.partition(":")[0] in source.kinds]
        if source.open is None or not mine:
            continue
        try:
            hits = await source.open_refs(user, mine)
        except Exception:
            if strict:
                raise
            continue
        out.extend(hits)
    return out


async def visible_links(
    user: UserContext, links: Iterable[Any], *, opened: Iterable[str] = (),
) -> list[Any]:
    """The links of *links* that *user* may see (§13.5 rule 2).

    *opened* holds the refs that the caller opened already, as the member,
    through the same ``open``. Each other end opens here, through
    :func:`open_refs`. Then :func:`shown_links` keeps a link only when both
    ends opened, and drops every AMBIGUOUS row.
    """
    links = list(links)
    known = set(opened)
    ask: list[str] = []
    for link in links:
        ends = link_ends(link)
        if not _usable(ends) or ends is None:
            continue
        ask.extend(r for r in ends[:2] if r not in known and r not in ask)
    hits = await open_hits(user, ask) if ask else []
    known |= {f"{h.kind}:{h.id}" for h in hits}
    return shown_links(links, known, evidence_of(hits))
