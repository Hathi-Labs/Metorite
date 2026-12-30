"""GET /search/company — one question to every app (WS-61 KR-1, ``knowledge_base.md`` §20.4).

One route, for agents and for later consumers. It is not a page a member
opens. It asks each source of :data:`gateway.retrieval.sources.REGISTRY` and
answers ``{query, hits, skipped}``. No chat model runs.

* **Meaning, when the org has it** (WS-61 KB-3c). With ``KNOWLEDGE_EMBED``
  on for the member's org, the route asks each source with ``meaning`` for
  ``hybrid``. Today that is Knowledge alone. Its route embeds the words
  once, within 0.8 s, and answers the lexical half when the door fails. So
  one search costs at most one embedding call and no chat model. With
  ``CONTEXT_RECENCY`` on, the meaning half is an ask of its own (below).

* **The member comes from the session.** The route takes ``q``, ``apps``,
  ``k``, ``after`` (a date, CX-1), ``verified``, ``explain`` and
  ``current_chat`` (HRD-21), and no tenant and no member can come from input
  (R5, R11). ``current_chat`` only takes a chat away. Each source passes this
  request's member to its app.
* **Each source checks its own gate.** The route adds no visibility rule of
  its own. A member without an app gets nothing from it.
* **The sources run at once, four at most** (HRD-4, D-FIND-6). The pool
  budget is small (``routes/shell/search.py`` records why), so
  :data:`FIND_SESSIONS` caps the sources of one gateway process. A fifth source
  waits for a slot. Each source has :data:`SOURCE_TIMEOUT_S` from the time it
  starts, and the whole answer has :data:`TOTAL_BUDGET_S`. A source that
  fails, refuses or runs out of time is left out and named in ``skipped``, in
  the order of the registry. It never fails the call.
* **Fusion by rank.** The scores of two apps do not compare, so the answer
  takes every app's first hit, then every app's second. An app named in
  ``apps`` goes first, in the order named.

**Recency, behind ``CONTEXT_RECENCY``** (WS-61 CX-1, ``company_context.md``
§3, §4.1, §4.2 and §4.5). Each request reads the flag from the cached
settings, so a change of the env file needs a restart. With it on:

* each app's hits are sorted by :func:`score`, which lowers an old hit by
  the half-life of its app, and never below :data:`FLOOR`. Then the apps
  interleave as above;
* Knowledge ranks a page past its review date lower (``reviewed``), in
  place of an age decay;
* ``after`` drops each hit stamped before it. Email and WhatsApp filter in
  their own SQL. Each other app is asked for :func:`pool` hits, and the
  route filters them BEFORE it cuts the list to ``k``, so old top matches
  cannot hide a newer one;
* each hit carries ``stamp``, and the answer names the apps it
  ``searched``: each app that answered, with its switch open.

**Fusion and meaning, behind the same flag** (WS-KG KG-3b,
``knowledge_graph.md`` §9). With it on:

* the answer is ONE list, sorted by :func:`score` across every app, in place
  of :func:`_interleave`. That score is reciprocal rank fusion with k = 60,
  lowered by age. A tie goes to the app named first, then to the lower rank;
* Email also asks its vector half and fuses it with its lexical half by the
  same rank sum (``kb_index.query.rrf_scores``). An org with no email vector
  gets the lexical answer, and it waits for no embed;
* the route opens a turn (:mod:`gateway.retrieval.turn_vector`), so the
  query is embedded once, for every source that asks.

With it off, the route does not read ``after`` at all, not even its
length, and the answer is the one of KR-1, byte for byte.

**A zero is not proof, behind the same flag** (WS-61 KR-ZERO, task 2974).
Each app matches every word of the query, so "Aroh Attero" finds nothing
when no record holds both words. With the flag on:

* the route starts the query embed at its start, as one task
  (:func:`turn_vector.start`), when a source with meaning is asked. A later
  search with the same words takes the kept vector and calls no door;
* the meaning half is its own ask, beside the word asks (task 6027,
  :func:`_ask_meaning`). Each source with meaning awaits that one task with
  no slot and no session, reads its vectors, and :func:`_with_meaning` adds
  what it found to the word hits. So a slow embed drops no word hit, and it
  holds no other source. The half ends :data:`MEANING_RESERVE_S` before
  :data:`TOTAL_BUDGET_S`;
* the answer says in ``meaning`` what became of that half: ``ran``,
  ``timed_out``, ``failed`` or ``off``. ``meaning_why`` names each source
  whose read by meaning did not answer, with ``timed_out`` or ``failed``
  (task 6027). With ``meaning`` ``ran``, another source answered. The key
  is absent when every read answered, and with ``MAIL_SEARCH_VECTOR_ORGS``
  off for the org (:func:`_meaning_why_on`). The log line is
  ``search.company.embed`` with ``ms`` (the embed), ``read_ms`` (the slowest
  vector read), ``read_fault`` (the worst end of a vector read),
  ``budget_ms``, ``cached``, ``waited`` (a source asked for the vector) and
  ``outcome``;
* when every app that answered found nothing, and the query holds 2 to 5
  bare words, the route asks again with each word alone (:func:`alone_words`),
  inside :data:`BROADEN_BUDGET_S`. Only the apps that answered are asked,
  and with no vector half. ``broadened`` names each word and its hits, and
  ``hits`` holds the merged hits with no repeated id. A query with an
  operator (a quote, ``or`` or a leading ``-``) is not broadened. A stop
  word and a one-letter word are not searched alone.

**A near spelling, behind ``FIND_ORGS``** (HRD-18b, task 3226,
``find_engine.md`` §3.1 rung 3, §3.2 and §3.3). It acts only with
``CONTEXT_RECENCY`` on. With it, the second pass starts on a MISS of
D-FIND-4 (:func:`_missed`): the best hit holds fewer than all the content
words, and zero hits is one kind of miss. The words alone run on that miss
too, and the hits of the first pass stay (:func:`_keep_first`). On a miss,
for a query with no operator:

* the route picks at most 3 words of 4 letters or more, first the words
  that no hit holds (:func:`find.near_words`, :func:`find.held`), and asks
  each source that can ``near`` for the
  names near them, all at once, inside :data:`NEAR_LOOKUP_S`. Each name comes
  from a row that the member can open, and ``acb_common.name_match`` scores
  it in the app's own module. A late or failed lookup gives no name;
* each source takes its own best spelling of each word, and a source with
  no names takes the best spelling of all (``name_match.best_spelling``).
  The apps that answered are asked again, before the words alone of
  KR-ZERO: the query with that one word replaced, then the spelling alone.
  Email asks for the mail from that sender (``sender=``), because a full
  text word never matches inside an address;
* each hit found so says ``matched_by`` ``near``, with ``word`` and ``as``.
  A hit that two rungs found keeps the copy with more words, then the lower
  rung (FIND-2b). ``near`` in the answer
  names each word, its spelling, its hits and ``held``: true when the word
  has a hit of its own (:func:`find.near_report`). The log line is
  ``search.company.near``, with no word.

**Related records, behind ``FIND_ORGS``** (FIND-3, task 3240,
``find_engine.md`` §3.1 rung 4, §3.5, §4.3 and §6). After every other pass,
:func:`_related_step` follows the links of the first 5 hits that are a deal,
lead, contact, person or company. The sources' ``related`` give ids and keys
(an address, a web domain), and their ``open`` gives the hits that the member
can open. Each related hit says ``matched_by`` ``related``, with ``from``
(the hit it came from), ``edge`` and ``via`` from the closed list
``find.EDGES``. They go to the answer key ``related``, never to ``hits``: at
most 3 for each hit, 15 in all, inside :data:`RELATED_BUDGET_S`. A record that
the member cannot open leaves no trace. The log line is
``search.company.related``, with counts only.

**The stored edges, behind ``GRAPH_SEARCH_ORGS``** (CI-R1b, task 4171,
``knowledge_graph.md`` §9.1). For an org that the flag names, the same step also
reads the ``kb_links`` edges of the chosen hits, in both directions, through
``gateway/kb_entities/graph.py``. Each neighbour then goes through the ``open``
of its app, as a live link does, and takes the code of its kind. A live link
comes first, and the budgets are the same. With ``verified`` asked, no
Knowledge page neighbour is added, because no ``open`` reads the care of a
page. A failed or late read gives the live links only. With the flag off, the
step reads no edge, and the answer is the one of FIND-3.

**The honest zero, the explain mode and the log line, behind ``FIND_ORGS``**
(FIND-4, task 3241, ``find_engine.md`` §3.6 and §3.7). Each value comes from
a closed list of :mod:`gateway.retrieval.find`:

* ``skipped_why`` names the reason of each app of ``skipped``: timed out,
  failed or refused. Its presence marks the answer of the flag for the tool;
* ``none_has_all`` is true only with proof that no record holds all the words
  (:func:`_none_has_all`): the answer misses, and one word found nothing
  alone and passes ``find.proves_absence``. The member typed it as it folds,
  no hit and no related record shows it, and the near lookup ran and gave no
  name of the word itself. A low ``covers``, or a first pass with no hit, is
  no proof. Each app that answered must declare ``Source.proves_absence``
  (:func:`_declared`, FIND-4b), and no source declares it yet. While
  ``find.ABSENCE_CLAIMS`` is off, it is never true;
* a zero answer gets ``where_else``: at most 3 entries, the skipped apps, the
  past chats while the search did not ask them (HRD-21), then the apps that
  are not open to the member. No entry names a record;
* ``explain`` runs each rung with no early stop and answers the trace of
  :func:`_explained` in place of the hits and the related records;
* each search writes one ``search.company.ladder`` line: the hits, the ms of
  each rung, ``miss`` and ``explain``. It holds no word, no name, no address
  and no id.

**The past chats, behind ``CHAT_SEARCH_ORGS``** (WS-FIND HRD-21, task 3225,
``find_engine.md`` §3.1 rung 6, §6 and D-FIND-5). The ``chat`` source reads the
member's own solo chats with Mira, never the current chat:

* the route asks it only when its switch is open for the member and the
  request names the current chat (:func:`_chat_current`). Else the source is
  not in the order at all, and the answer is the one of before HRD-21, byte
  for byte. With no current chat, no past chat shows;
* it answers in pass 1 only. Its hits leave ``found`` before the miss rule,
  the words alone and the near step, and they join the one list again before
  :func:`by_fusion`. With ``FIND_ORGS`` on, each says ``matched_by`` ``chat``;
* "Where else" names the past chats only when the search did not ask them,
  and never names ``chat`` as an app that is not open. The trace gives rung 6
  one row (``find.trace_rows``).

**A gap, behind ``KNOWLEDGE_GAPS``** (WS-61 KB-9a, ``knowledge_base.md``
§8.4 door 3). When Knowledge answered with zero hits, the route hands the
words to ``routes/knowledge/gaps.schedule_gap``. That function checks the
flag, the member and the skip rules, and it adds the write to the route's
``BackgroundTasks``. So the write runs after the answer, in its own tenant
session, and it never fails the search. A Knowledge source that failed or
was skipped writes no gap. The answer itself does not change.
"""

from __future__ import annotations

import asyncio
import logging
import math
import weakref
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, NamedTuple

from acb_auth import UserContext, get_current_user
from acb_common import get_logger, name_match
from acb_common.name_match import NearName
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from gateway.kb_entities import visibility
from gateway.retrieval import find, turn_vector
from gateway.retrieval.sources import (
    REGISTRY,
    Hit,
    agent_closed,
    email_meaning_on,
    holds,
    studio_meaning_on,
)

logger = logging.getLogger(__name__)
#: The house logger, so the KR-ZERO lines reach the journal. They hold no word
#: of the query.
_events = get_logger("gateway.retrieval.company")

router = APIRouter(prefix="/search", tags=["search"])

#: Seconds one source may take.
SOURCE_TIMEOUT_S = 1.5
#: Seconds for the whole answer, all sources together.
TOTAL_BUDGET_S = 4.0
#: The length of the words, after the spaces are folded.
MIN_CHARS = 2
MAX_CHARS = 300
#: Hits for each app.
DEFAULT_K = 10
MAX_K = 10

#: Seconds the one query embed of a turn may take (KR-ZERO, task 6027). The
#: task starts with the route. On 2026-12-10 the embeds that came in time on
#: production took 1.2 s on average. The vector reads after it keep at least 1 s.
EMBED_BUDGET_S = 2.5
#: The meaning half of pass 1 stops this long before :data:`TOTAL_BUDGET_S`
#: (task 6027). So a late half leaves pass 2 its full BROADEN_BUDGET_S inside
#: ANSWER_CAP_S.
MEANING_RESERVE_S = 0.5
#: Seconds for the second pass of a zero answer, each word alone (KR-ZERO).
#: The words share it equally, and each source keeps SOURCE_TIMEOUT_S.
BROADEN_BUDGET_S = 2.5
#: Seconds for the whole answer, both passes together (KR-ZERO). The second
#: pass stops here, so the worst case is 1.5 times TOTAL_BUDGET_S, not 2 times.
ANSWER_CAP_S = 6.0
#: The least time worth a second pass. Under it, the zero answer goes at once.
BROADEN_FLOOR_S = 0.2
#: A zero answer asks again only when the query holds this many bare words.
BROADEN_MIN_WORDS = 2
BROADEN_MAX_WORDS = 5
#: Seconds for the near lookup of rung 3 (HRD-18b, ``find_engine.md`` §3.2).
#: Each name source runs at once, in this time, inside the second pass.
NEAR_LOOKUP_S = 0.5
#: The most names that one source gives for one word of the near lookup.
NEAR_NAMES_K = 5
#: The most of the second pass that the near step takes, lookup and asks,
#: when the words alone follow it. They keep the rest (HRD-18b review, P2-a).
NEAR_SHARE = 1 / 3
#: Seconds for rung 4, the related records (FIND-3, ``find_engine.md`` §3.1
#: and §3.2). The step starts after the merge, and it also stops at
#: ANSWER_CAP_S. What finished by then answers. A late read gives nothing,
#: and it is not named in ``skipped``.
RELATED_BUDGET_S = 1.0
#: The hits whose links rung 4 follows: the first of the answer that are a
#: deal, lead, contact, person or company.
RELATED_HITS = 5
#: The most related records of one hit, and of one answer.
RELATED_PER_HIT = 3
RELATED_MAX = 15
#: The card of one record (KG-7, the card mode of ``resolve_name``, D-FIND-3):
#: the most related records of the one record, in the same token budget.
CARD_PER_HIT = 12
#: The most seconds of the card's related step.
CARD_BUDGET_S = 1.5
#: The tokens of the related block (``knowledge_graph.md`` §7.1). The count is
#: the characters of the printed lines divided by 4. No tokenizer runs.
RELATED_TOKENS = 1500
#: The characters that a printed line adds to the fields of a related hit:
#: the marks, the date words, the bracket of §3.5 and ``full_id``.
RELATED_LINE_CHARS = 120
#: The English stop words of Postgres (``english.stop``). The full-text half
#: of each app drops them, so a stop word alone finds nothing useful.
_STOP_TEXT = (
    "i me my myself we our ours ourselves you your yours yourself yourselves he "
    "him his himself she her hers herself it its itself they them their theirs "
    "themselves what which who whom this that these those am is are was were be "
    "been being have has had having do does did doing a an the and but if or "
    "because as until while of at by for with about against between into "
    "through during before after above below to from up down in out on off over "
    "under again further then once here there when where why how all any both "
    "each few more most other some such no nor not only own same so than too "
    "very s t can will just don should now"
)
STOP_WORDS: frozenset[str] = frozenset(_STOP_TEXT.split(" "))
#: The quote marks that make a phrase. A query with one is not broadened.
_QUOTE_MARKS = ('"', "“", "”")
#: The marks taken off the two ends of a word before it is searched alone.
#: ``find.typed_alone`` takes the same marks off a typed token (FIND-4).
_EDGE_MARKS = find.EDGE_MARKS


def bare_words(words: str) -> list[str] | None:
    """The words of *words*, or ``None`` when it holds a search operator.

    The operators of ``websearch_to_tsquery``: a quote mark, the word ``or``
    and a word that starts with ``-``. Pure (KR-ZERO).
    """
    if any(mark in words for mark in _QUOTE_MARKS):
        return None
    tokens = words.split()
    if any(t.lower() == "or" or t.startswith("-") for t in tokens):
        return None
    return tokens


def alone_words(words: str) -> list[str]:
    """The words to search alone after a zero answer, in order (KR-ZERO).

    Empty unless *words* holds 2 to 5 bare words. A stop word, a word of one
    letter and a repeated word are left out. Pure.
    """
    tokens = bare_words(words)
    if tokens is None or not BROADEN_MIN_WORDS <= len(tokens) <= BROADEN_MAX_WORDS:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        word = token.strip(_EDGE_MARKS)
        low = word.lower()
        if len(word) < 2 or low in STOP_WORDS or low in seen:
            continue
        seen.add(low)
        out.append(word)
    return out

#: The constant of the rank term of :func:`score` (§4.1).
RANK_K = 60
#: The lowest share of its score that age leaves a hit (§4.1). An old exact
#: match drops behind a new one, and stays in the list.
FLOOR = 0.35
#: The half-life of each app, in days (§4.1). An app with no entry does not
#: decay: Knowledge ranks by review state (§4.2), and a person does not age.
#: The eval of CX-2 may change these numbers, and nothing else may.
TAU_DAYS: dict[str, float] = {
    "email": 90.0,
    "whatsapp": 60.0,
    "tasks": 180.0,
    "crm": 180.0,
    "artifacts": 180.0,
    "chat": 120.0,
}


def recency_enabled() -> bool:
    """True when ``CONTEXT_RECENCY`` is on. Default off.

    The one reader is in ``acb_skills``, so the route, the tool and the
    persona read one flag. It reads the cached settings, so a change of the
    env file takes effect after a restart.
    """
    from acb_skills.company_search_tools import context_recency_enabled

    return context_recency_enabled()


def _instant(value: str | None) -> datetime | None:
    """ISO text as an aware instant, or ``None``. A date is its midnight UTC."""
    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _superseded(hit: Hit) -> float:
    """The factor of a record that another record replaces (§4.4).

    Always 1.0 here. CX-1b sets 0.5 for a superseded record.
    """
    return 1.0


def score(hit: Hit, rank: int, now: datetime) -> float:
    """The score of §4.1 for the hit at *rank* (from 1) of its own app.

    ``1 / (60 + rank) * max(FLOOR, exp(-age / TAU)) * SUPERSEDED``, with the
    age in days of the hit's ``stamp``. An app with no half-life, and a hit
    with no stamp, take a decay of 1.0. Pure: *now* is the clock.
    """
    decay = 1.0
    tau = TAU_DAYS.get(hit.app)
    stamped = _instant(hit.stamp)
    if tau and stamped is not None:
        age = max(0.0, (now - stamped).total_seconds() / 86400.0)
        decay = max(FLOOR, math.exp(-age / tau))
    return 1.0 / (RANK_K + rank) * decay * _superseded(hit)


def by_recency(hits: list[Hit], now: datetime) -> list[Hit]:
    """One app's hits, sorted by :func:`score`. A tie keeps the app's order."""
    scored = [(score(h, rank, now), rank, h) for rank, h in enumerate(hits, start=1)]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [h for _s, _r, h in scored]


#: The most characters of ``after``, checked only with the flag on.
AFTER_MAX_CHARS = 40
#: The most hits an app is asked for when ``after`` filters after the read.
#: Each app's own search accepts it: tasks 50, CRM a page, artifacts 200,
#: and Knowledge 20, its route's own maximum.
POOL_MAX = 20


def pool(k: int) -> int:
    """The hits to ask an app for when ``after`` filters after the read."""
    return max(k, min(4 * k, POOL_MAX))


def _after(value: str | None) -> datetime | None:
    """``after`` as an aware instant. A bad value is a 422 (§4.5).

    Called only with the flag on. The route declares no constraint on the
    parameter, so with the flag off no value of it is ever refused.
    """
    raw = (value or "").strip()
    if not raw:
        return None
    if len(raw) > AFTER_MAX_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"'after' is a date of at most {AFTER_MAX_CHARS} characters.",
        )
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=422, detail="'after' is a date, for example 2026-10-01.",
        ) from None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _kept(hit: Hit, after: datetime) -> bool:
    """False when the hit's stamp is before *after*. No stamp is kept."""
    stamped = _instant(hit.stamp)
    return stamped is None or stamped >= after


def _known(user: UserContext) -> list[str]:
    """The source keys that the route knows for *user*, in the order of the
    registry. ``chat`` is known only while ``CHAT_SEARCH_ORGS`` names the org
    (HRD-21). So with the flag off, ``apps=chat`` and the 422 of an unknown
    app are the ones of before HRD-21, byte for byte, and no text names a
    dark source."""
    named = find.chat_search_named(user.organization_id)
    return [key for key in _searched_keys() if key != find.CHAT_KEY or named]


def _searched_keys() -> list[str]:
    """The keys of the sources that the route searches, in registry order. A
    source that only opens graph neighbours (``searched=False``, KG-20) is
    never asked, named or traced, so the answer is the one of before it."""
    return [key for key, source in REGISTRY.items() if source.searched]


def _order(apps: str | None, user: UserContext) -> list[str]:
    """The source keys to ask, the named ones first. An unknown key is a 422."""
    known = _known(user)
    named = [a.strip().lower() for a in (apps or "").split(",") if a.strip()]
    unknown = [a for a in named if a not in known]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown app {unknown[0]!r}. One of: {', '.join(known)}.",
        )
    first = list(dict.fromkeys(named))
    return first + [key for key in known if key not in first]


def _meaning_allowed(user: UserContext) -> bool:
    """True when ``KNOWLEDGE_EMBED`` names the member's org (KB-3c).

    The org comes from the session's ``UserContext``, never from the query.
    The flag module is read at call time: it lives under ``routes``.
    """
    from gateway.routes.knowledge import flags

    return flags.knowledge_embed_allowed(user.organization_id)


def _note_gap(background: BackgroundTasks | None, user: UserContext, words: str,
              knowledge_hits: int | None) -> None:
    """Hand a Knowledge miss to the gap write (KB-9a). It never raises.

    The gap module is read at call time: it lives under ``routes``, and it
    opens the session, so this package stays free of SQL.
    """
    if background is None or knowledge_hits != 0:
        return
    try:
        from gateway.routes.knowledge import gaps

        gaps.schedule_gap(background, user, words, knowledge_hits)
    except Exception as exc:
        logger.warning("search.company gap skipped", extra={"error": type(exc).__name__})


def _interleave(order: list[str], found: dict[str, list[Hit]]) -> list[Hit]:
    """Every app's first hit, then every app's second, in *order*."""
    out: list[Hit] = []
    depth = max((len(h) for h in found.values()), default=0)
    for rank in range(depth):
        for key in order:
            hits = found.get(key) or []
            if rank < len(hits):
                out.append(hits[rank])
    return out


def by_fusion(order: list[str], found: dict[str, list[Hit]], now: datetime,
              *, covered: bool = False) -> list[Hit]:
    """ONE list for every app, sorted by :func:`score` (KG-3b).

    Each app's list is ranked from 1 in the order it arrived. A tie goes to
    the app that comes first in *order*, then to the lower rank. Pure.

    *covered* (FIND-2, ``find_engine.md`` §3.4) puts two keys before the
    score: the hit that holds more of the query's words, then the lower rung.
    """
    place = {key: i for i, key in enumerate(order)}
    scored = [
        (score(h, rank, now), place.get(key, len(place)), rank, h)
        for key, hits in found.items()
        for rank, h in enumerate(hits, start=1)
    ]
    if covered:
        scored.sort(key=lambda item: (
            -(item[3].covers or 0), find.rung_of(item[3].matched_by),
            -item[0], item[1], item[2],
        ))
    else:
        scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [h for _s, _p, _r, h in scored]


def _never_open(user: UserContext, key: str) -> bool:
    """True when *key* was never open for *user*, so "ran out of time" would be
    false for it (WS-STU C5a, KR-ZERO review of 2026-11-14).

    Only the ``studio`` source today: while ``STUDIO_SEARCH_ORGS`` holds no org
    it is dark, and a member who holds ``feature:studio`` must get the answer of
    a member who does not, with the flag off and on. crm, artifacts and
    knowledge keep their KR-1 behaviour here until their owners decide the same
    for them (a closed switch of theirs is named "skipped" when the time is
    out). Fence: ``test_company_search_studio_off.py``."""
    return key == "studio" and not REGISTRY[key].reaches(user)


#: The most sources one gateway process asks at once (D-FIND-6, HRD-4). One
#: process has 7 async sessions and 2 more, and a search must leave room for
#: every other request. A fifth source waits for a slot.
FIND_SESSIONS = 4
#: The most of those slots that the meaning half holds (task 6027). A vector
#: read may take seconds, so the word asks of every member keep the others.
MEANING_SESSIONS = 2

#: One semaphore for each running event loop, so the cap holds for the whole
#: process, and a test that starts a new loop gets a fresh one.
_SLOTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)
#: The same, for :data:`MEANING_SESSIONS`.
_MEANING_SLOTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary()
)


def _slots() -> asyncio.Semaphore:
    """The semaphore of :data:`FIND_SESSIONS` slots for the running loop."""
    loop = asyncio.get_running_loop()
    slots = _SLOTS.get(loop)
    if slots is None:
        slots = _SLOTS[loop] = asyncio.Semaphore(FIND_SESSIONS)
    return slots


def _meaning_slots() -> asyncio.Semaphore:
    """The semaphore of :data:`MEANING_SESSIONS` for the running loop."""
    loop = asyncio.get_running_loop()
    slots = _MEANING_SLOTS.get(loop)
    if slots is None:
        slots = _MEANING_SLOTS[loop] = asyncio.Semaphore(MEANING_SESSIONS)
    return slots


class _Asked(NamedTuple):
    """What one ask of one source gave (HRD-4, FIND-4)."""

    #: ``ok``, ``skip`` or ``quiet``.
    state: str
    hits: list[Hit] | None = None
    #: Why a ``skip``: a reason of ``find.SKIP_REASONS``.
    why: str | None = None
    #: The time from the slot to the answer, in ms.
    ms: int = 0
    #: False when the source had no time left at its slot.
    ran: bool = True


def _ms_since(loop: asyncio.AbstractEventLoop, started: float) -> int:
    """The ms from *started* to now on the loop's clock."""
    return max(0, round((loop.time() - started) * 1000))


def _failure(exc: BaseException) -> str:
    """The reason of ``find.SKIP_REASONS`` for an error of one read (FIND-4)."""
    if isinstance(exc, TimeoutError):
        return "timed_out"
    if isinstance(exc, HTTPException):
        return "refused"
    return "failed"


async def _ask_one(
    user: UserContext, key: str, words: str, per_app: int, *,
    hybrid: bool, options: dict[str, Any], since: datetime | None,
    deadline: float,
) -> _Asked:
    """Ask one source for a slot, then for its hits (HRD-4).

    Its state is ``ok`` with the hits, ``skip`` or ``quiet``. A source that
    was never open and has no time left is ``quiet``: it is not named in
    ``skipped``. Its time starts when it takes a slot, not before. A ``skip``
    says why (FIND-4): ``timed_out`` (also with no time left at its slot),
    ``refused`` (the app's ``HTTPException``) or ``failed``.
    """
    loop = asyncio.get_running_loop()
    async with _slots():
        started = loop.time()
        left = deadline - started
        if left <= 0.05:
            if _never_open(user, key):
                return _Asked("quiet", ran=False)
            return _Asked("skip", why="timed_out", ran=False)
        try:
            # With `after`, an app that cannot filter by date is asked for a
            # pool, and the filter runs before the cut to `per_app`.
            source = REGISTRY[key]
            ask = pool(per_app) if since is not None and not source.dated else per_app
            span = min(SOURCE_TIMEOUT_S, left)
            timed = {"budget_s": span} if source.timed else {}
            hits = await asyncio.wait_for(
                source.find(user, words, ask, hybrid=hybrid, **timed, **options),
                span,
            )
        except HTTPException:
            # The app's own refusal: a query too short for it, an access rule.
            return _Asked("skip", why="refused", ms=_ms_since(loop, started))
        except TimeoutError:
            logger.info("search.company source timed out", extra={"source": key})
            return _Asked("skip", why="timed_out", ms=_ms_since(loop, started))
        except Exception as exc:
            # The error's TYPE only. A database error's text can carry the
            # query's parameters, which hold the member's words and address.
            logger.warning(
                "search.company source failed",
                extra={"source": key, "error": type(exc).__name__},
            )
            return _Asked("skip", why="failed", ms=_ms_since(loop, started))
    return _Asked("ok", list(hits), ms=_ms_since(loop, started))


async def _ask_each(
    user: UserContext, words: str, order: list[str], per_app: int, *,
    hybrid: bool, options: dict[str, Any], since: datetime | None,
    deadline: float, notes: dict[str, dict[str, Any]] | None = None,
) -> tuple[dict[str, list[Hit]], list[str], int | None]:
    """Ask each source of *order* once, at once, before *deadline*.

    At most :data:`FIND_SESSIONS` sources run together, and each has its own
    :data:`SOURCE_TIMEOUT_S` from the moment it starts, so a slow source does
    not hold a fast one. It returns the hits of each app that answered, the
    apps it skipped, and the hits Knowledge answered before ``after`` filtered
    them (KB-9a). Both lists follow *order*, whatever finishes first.

    *notes* (FIND-4) keeps, for each source, its outcome, its hits and its
    time, with :func:`find.add_note`. ``None`` keeps nothing.
    """
    answers = await asyncio.gather(*(
        _ask_one(
            user, key, words, per_app, hybrid=hybrid, options=options,
            since=since, deadline=deadline,
        )
        for key in order
    ))
    found: dict[str, list[Hit]] = {}
    skipped: list[str] = []
    knowledge_hits: int | None = None
    for key, asked in zip(order, answers, strict=True):
        if asked.state == "skip":
            skipped.append(key)
            find.add_note(notes, key, asked.why or "failed", ms=asked.ms, ran=asked.ran)
        elif asked.state == "ok":
            hits = asked.hits
            assert hits is not None
            if key == "knowledge":
                knowledge_hits = len(hits)
            if since is not None:
                hits = [h for h in hits if _kept(h, since)]
            found[key] = hits[:per_app]
            find.add_note(notes, key, "ok" if found[key] else "empty",
                          hits=len(found[key]), ms=asked.ms)
        else:
            find.add_note(notes, key, "closed", ran=False)
    return found, skipped, knowledge_hits


def _meaning_keys(user: UserContext, order: list[str], hybrid: bool) -> list[str]:
    """The sources of *order* that ask for the query's vector (KR-ZERO).

    Knowledge asks when ``KNOWLEDGE_EMBED`` names the org (*hybrid*). Email
    asks when ``EMAIL_SEMANTIC_SEARCH_ENABLED`` is on. Studio asks when
    ``STUDIO_SEARCH_MEANING_ORGS`` names the org (BRAIN-10c). The member holds
    each app of *order* already.
    """
    wanted = {"knowledge": hybrid, "email": "email" in order and email_meaning_on(),
              "studio": "studio" in order and studio_meaning_on(user)}
    return [key for key in order if wanted.get(key)]


def _start_embed(user: UserContext, words: str) -> None:
    """Start the one embed of this turn, with :data:`EMBED_BUDGET_S` (KR-ZERO).

    The org comes from the session. The door module is read at call time, as
    each source reads its app.
    """
    from gateway.kb_index import query as kb_query

    org = user.organization_id
    turn_vector.start(
        org, words,
        lambda: kb_query.turn_embed(org, words, timeout=EMBED_BUDGET_S),
        budget_s=EMBED_BUDGET_S,
    )


class _Slot:
    """One slot for the meaning half, which its holder may give back for a wait.

    It is a place of :func:`_meaning_slots` and then a slot of :func:`_slots`,
    always in that order, so a holder that waits for a place holds no slot.
    ``async with`` takes both, and gives them back at the end when the holder
    still has them (task 6027).
    """

    def __init__(self) -> None:
        self._places = _meaning_slots()
        self._slots = _slots()
        self._held = False

    async def take(self) -> None:
        await self._places.acquire()
        try:
            await self._slots.acquire()
        except BaseException:  # a cancel while it waits for the slot
            self._places.release()
            raise
        self._held = True

    def give_back(self) -> None:
        if self._held:
            self._held = False
            self._slots.release()
            self._places.release()

    async def __aenter__(self) -> _Slot:
        await self.take()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        self.give_back()


async def _ask_meaning_of(
    user: UserContext, key: str, words: str, per_app: int, *,
    options: dict[str, Any], since: datetime | None, until: float,
) -> list[Hit] | None:
    """The hits of one source by meaning, before *until*, or ``None``.

    The source reads what it needs in a :class:`_Slot`, and its wait for one
    counts in its time. Its wait for the vector holds no slot, so a slow embed
    never holds another source. A late or failed read gives ``None``, and the
    word hits stay as they are. The log line holds the source key and the
    reason, and no word.
    """
    loop = asyncio.get_running_loop()
    source = REGISTRY[key]
    ask = pool(per_app) if since is not None and not source.dated else per_app
    came: float | None = None
    slot = _Slot()

    async def vector(q: str) -> list[float] | None:
        nonlocal came
        slot.give_back()
        got = await turn_vector.wait(user.organization_id, q, until - loop.time())
        if got is not None:
            came = loop.time()
            await slot.take()
        return got

    async def read() -> list[Hit]:
        async with slot:
            timed = {"budget_s": until - loop.time()} if source.timed else {}
            return list(await source.find(
                user, words, ask, hybrid=True, vector=vector, **timed, **options))

    fault: str | None = None
    hits: list[Hit] | None = None
    try:
        hits = await asyncio.wait_for(read(), max(0.0, until - loop.time()))
    except Exception as exc:
        late = isinstance(exc, TimeoutError)
        fault = turn_vector.MEANING_TIMED_OUT if late else turn_vector.MEANING_FAILED
        logger.log(logging.INFO if late else logging.WARNING,
                   "search.company vectors skipped",
                   extra={"source": key, "why": fault, "error": type(exc).__name__})
    if came is not None or fault is not None:
        turn_vector.note_read(None if came is None else _ms_since(loop, came), fault,
                              source=key if _meaning_why_on(user) else None)
    return hits if came is not None else None


def _meaning_why_on(user: UserContext) -> bool:
    """True when the answer carries ``meaning_why`` (task 6027).

    It ships dark with the vector read of Email: only an org of
    ``MAIL_SEARCH_VECTOR_ORGS``. With the flag off, the answer and the text
    of the search tool are the ones of before. The module is read at call
    time, as each source reads its app.
    """
    from gateway.routes.email.transport.search import vector_read_allowed

    return vector_read_allowed(user.organization_id)


async def _ask_meaning(
    user: UserContext, words: str, keys: list[str], per_app: int, *,
    options: dict[str, Any], since: datetime | None, until: float,
) -> dict[str, list[Hit]]:
    """The hits by meaning of each source of *keys*, all at once (task 6027).

    A source with no such hit is not in the answer.
    """
    answers = await asyncio.gather(*(
        _ask_meaning_of(user, key, words, per_app, options=options, since=since, until=until)
        for key in keys
    ))
    return {key: hits for key, hits in zip(keys, answers, strict=True) if hits}


def _with_meaning(
    found: dict[str, list[Hit]], meant: dict[str, list[Hit]], per_app: int,
    since: datetime | None,
) -> dict[str, list[Hit]]:
    """*found* with the hits by meaning (task 6027). Pure.

    Knowledge gives one list that holds its word hits too, so it takes the
    place of them. Email and Studio give their vector hits alone, so the two lists fuse by
    the rank sum of KG-3b. A source whose word ask gave no answer stays out.
    """
    from gateway.kb_index.query import rrf_scores

    out = dict(found)
    for key, hits in meant.items():
        if since is not None:
            hits = [h for h in hits if _kept(h, since)]
        if key not in found or not hits:
            continue
        if not REGISTRY[key].meaning:
            scores, items = rrf_scores((found[key], hits), key=lambda h: h.id)
            # `sorted` is stable, so the first seen wins a tie: the word hit.
            hits = [items[i] for i in sorted(items, key=lambda i: -scores[i])]
        out[key] = hits[:per_app]
    return out


async def _pass_one(
    user: UserContext, words: str, order: list[str], per_app: int, *,
    meaning_keys: list[str], hybrid: bool, recency: bool, options: dict[str, Any],
    since: datetime | None, deadline: float, notes: dict[str, dict[str, Any]],
) -> tuple[dict[str, list[Hit]], list[str], int | None, str, dict[str, str]]:
    """Pass 1: the word ask of each source of *order*, and beside them the
    meaning ask of each source of *meaning_keys* (task 6027).

    It returns what :func:`_ask_each` does, with the hits by meaning added,
    what became of the meaning half, and the end of each source whose read by
    meaning did not answer (:func:`turn_vector.read_faults`). With the flag
    off there is no meaning ask, and Knowledge answers its own two halves, as
    in KR-1.
    """
    meaning = turn_vector.MEANING_OFF
    meaning_why: dict[str, str] = {}
    if meaning_keys:
        # KR-ZERO: the embed runs while the keyword sources run.
        _start_embed(user, words)
    try:
        (found, skipped, knowledge_hits), meant = await asyncio.gather(
            _ask_each(
                user, words, order, per_app, hybrid=hybrid and not recency,
                options=options, since=since, deadline=deadline, notes=notes,
            ),
            _ask_meaning(
                user, words, meaning_keys, per_app, options=options, since=since,
                until=deadline - MEANING_RESERVE_S,
            ),
        )
    finally:
        if recency:
            meaning = turn_vector.outcome()
            meaning_why = turn_vector.read_faults() if _meaning_why_on(user) else {}
            if meaning != turn_vector.MEANING_OFF:
                _events.info(
                    "search.company.embed", ms=turn_vector.embed_ms(), outcome=meaning,
                    read_ms=turn_vector.read_ms(), read_fault=turn_vector.read_fault(),
                    budget_ms=round(EMBED_BUDGET_S * 1000),
                    cached=turn_vector.cached(), waited=turn_vector.waited(),
                )
            turn_vector.end_turn()
    if knowledge_hits is not None:
        # A page found by meaning alone is no gap (KB-9a).
        knowledge_hits = max(knowledge_hits, len(meant.get("knowledge", [])))
    return (_with_meaning(found, meant, per_app, since), skipped, knowledge_hits, meaning,
            meaning_why)


def _merge(order: list[str], passes: list[dict[str, list[Hit]]],
           per_app: int) -> dict[str, list[Hit]]:
    """The hits of each app over every word, with no repeated id (KR-ZERO).

    Each app takes the first hit of each word, then the second, and keeps
    at most *per_app*. Pure.
    """
    merged: dict[str, list[Hit]] = {}
    for key in order:
        lists = [found.get(key) or [] for found in passes]
        out: list[Hit] = []
        seen: set[str] = set()
        for rank in range(max((len(hits) for hits in lists), default=0)):
            for hits in lists:
                if rank < len(hits) and hits[rank].id not in seen:
                    seen.add(hits[rank].id)
                    out.append(hits[rank])
        merged[key] = out[:per_app]
    return merged


async def _broaden(
    user: UserContext, alone: list[str], asked: list[str], per_app: int, *,
    options: dict[str, Any], since: datetime | None, until: float,
    tag: list[str] | None = None, notes: dict[str, dict[str, Any]] | None = None,
    query: str = "",
) -> tuple[list[dict[str, Any]], dict[str, list[Hit]]]:
    """Ask the apps of *asked* again with each word alone, before *until*.

    Each word takes an equal share of the time left, and an unused share
    goes to the next word. No vector half runs. It returns what each word
    found (``broadened``) and the merged hits of each app (KR-ZERO). *tag* is
    the content words of the query, set only with ``FIND_ORGS`` on (FIND-2).
    *notes* keeps what each source did over every word (FIND-4).

    A word that the member typed in *query* with a letter of
    ``name_match.LETTERS`` is asked twice in its share: as typed, then folded
    (``find.searchable``, task 5427). "Øyvind" then finds «Øyvind» and
    «Oyvind», and the two asks give one entry of the report.
    """
    loop = asyncio.get_running_loop()
    report: list[dict[str, Any]] = []
    passes: list[dict[str, list[Hit]]] = []
    for i, word in enumerate(alone):
        ends = loop.time() + max(0.0, until - loop.time()) / (len(alone) - i)
        forms = [word]
        if tag is not None and (raw := find.searchable(find.asked_form(query, word), word)) != word:
            forms = [raw, word]
        got: list[dict[str, list[Hit]]] = []
        skipped: list[str] = []
        for j, form in enumerate(forms):
            share = max(0.0, ends - loop.time()) / (len(forms) - j)
            hits_of, missing, _knowledge = await _ask_each(
                user, form, asked, per_app, hybrid=False, options=options,
                since=since, deadline=loop.time() + share, notes=notes,
            )
            got.append(hits_of)
            skipped += [key for key in missing if key not in skipped]
        found = got[0] if len(got) == 1 else _merge(asked, got, per_app)
        if tag is not None:
            # FIND-2: each hit says which word found it, and how many it holds.
            found = {
                key: [find.stamped(h, tag, "word", word=word) for h in hits]
                for key, hits in found.items()
            }
        passes.append(found)
        report.append({
            "word": word, "hits": sum(len(hits) for hits in found.values()),
            "skipped": skipped,
        })
    return report, _merge(asked, passes, per_app)


# ── Rung 3: the near spelling (HRD-18b) ─────────────────────────────────────

@dataclass(frozen=True)
class NearAsk:
    """One ask of the near step: *q* to the apps of *keys*. *sender* asks
    Email for the mail from that sender, and *rest*, the other words of the
    query, still filter that mail. *word* is the content word that the
    spelling *spelling* stands for."""

    q: str
    keys: tuple[str, ...]
    word: str
    spelling: str
    sender: str | None = None
    rest: str = ""


async def _near_lookup(
    user: UserContext, words: list[str], keys: list[str], until: float,
    notes: dict[str, dict[str, Any]] | None = None, answered: set[str] | None = None,
) -> dict[str, dict[str, list[NearName]]]:
    """The names near *words*, from each source of *keys* that can ``near``.

    The sources run at once, each inside :data:`NEAR_LOOKUP_S` and *until*.
    A source that fails, refuses or runs late gives no name. It is not named
    in ``skipped``, because its search still answered. The log line holds
    the source key and the error type, and no word. *notes* keeps the
    outcome and the time of each lookup, with no hit: a name is not a record
    (FIND-4). *answered* gets the key of each source whose lookup answered in
    time, with no error.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + min(NEAR_LOOKUP_S, until - loop.time())
    able = [key for key in keys if REGISTRY[key].near is not None]
    if deadline - loop.time() <= 0.05 or not able:
        return {}

    async def one(key: str) -> tuple[str, dict[str, list[NearName]]]:
        # Each lookup holds one session, so it takes a slot of FIND_SESSIONS
        # as a source does (HRD-4). Its time runs to the one deadline.
        async with _slots():
            started = loop.time()
            left = deadline - started
            if left <= 0.05:
                find.add_note(notes, key, "timed_out", ran=False)
                return key, {}
            try:
                got = await asyncio.wait_for(
                    REGISTRY[key].near_names(user, words, NEAR_NAMES_K), left,
                )
            except Exception as exc:
                logger.info("search.company near lookup skipped",
                            extra={"source": key, "error": type(exc).__name__})
                find.add_note(notes, key, _failure(exc), ms=_ms_since(loop, started))
                return key, {}
        got = got if isinstance(got, dict) else {}
        # A name is no hit: the asks of the step decide `ok`.
        find.add_note(notes, key, "empty", ms=_ms_since(loop, started))
        if answered is not None:
            # FIND-4: this source's names are complete evidence for the proof.
            answered.add(key)
        return key, got

    return {key: got for key, got in await asyncio.gather(*(one(key) for key in able)) if got}


def near_asks(
    words_of: list[str], chosen: list[str], names: dict[str, dict[str, list[NearName]]],
    asked: list[str], query: str = "",
) -> list[NearAsk]:
    """The asks of the near step: ONE for each word of *chosen*, so at most
    ``name_match.NEAR_MAX_WORDS`` (HRD-18b review of 2026-11-16, P2-a). Pure.

    The ask is the whole query, *words_of*, with that one word replaced by
    the best spelling of all the sources (``name_match.best_spelling``: the
    score, then the raw trigrams), to each app of *asked* (round 3, P2-1).
    An app with ``senders`` (Email) reads the mail from its own best sender
    in the same ask (``sender``), because a full-text word never matches
    inside an address. The other words (``rest``) still filter that mail,
    so an old order of the sender comes back, and his newest chatter does
    not.

    *query* is the query as typed. No app folds the letters of
    ``name_match.LETTERS`` in its SQL, so a word or a spelling that holds one
    goes as it is written (``find.searchable``, task 5427).
    """
    out: list[NearAsk] = []
    raw = {w: find.searchable(find.asked_form(query, w), w) for w in words_of}
    for word in chosen:
        typed = find.asked_form(query, word)
        every = name_match.best_spelling(
            typed, [n for by_word in names.values() for n in by_word.get(word, [])])
        if every is None or not asked:
            continue
        sender = next((
            mine.spelling for key in asked if REGISTRY[key].senders
            and (mine := name_match.best_spelling(typed, names.get(key, {}).get(word, [])))
        ), None)
        out.append(NearAsk(
            " ".join(
                find.searchable(every.spelling, spelt) if w == word else raw[w]
                for w, spelt in zip(words_of, find.spelled(words_of, word, every.spelling),
                                    strict=True)),
            tuple(asked), word, every.spelling, sender=sender,
            rest=" ".join(raw[w] for w in words_of if w != word),
        ))
    return out


def _missed(found: dict[str, list[Hit]], words_of: list[str] | None, query: str) -> bool:
    """True when the first pass missed, so the second pass may run.

    Off (*words_of* is None), the rule of KR-ZERO: an app answered, and every
    app that answered found nothing. On (``FIND_ORGS``), the rule of D-FIND-4
    (``find_engine.md`` §3.3): the best hit holds fewer than all the content
    words, each spelt as in *query* (``find.as_typed``, task 5427). Zero hits
    is one kind of miss. Pure.
    """
    if not found:
        return False
    if words_of is None:
        return not any(found.values())
    return find.missed(found, words_of, query)


def _keep_first(found: dict[str, list[Hit]], wide: dict[str, list[Hit]],
                words_of: list[str] | None, order: list[str],
                per_app: int) -> dict[str, list[Hit]]:
    """The hits after the words alone. Off, *wide* replaces *found*, as in
    KR-ZERO, because the first pass found nothing. On, the first pass may hold
    hits (a miss of D-FIND-4), so :func:`_merge_near` adds *wide* to them.
    On a first pass with no hit, that is *wide*, byte for byte. Pure."""
    if words_of is None:
        return wide
    return _merge_near(found, [wide], order, per_app)


def _first_in_order(hit: Hit) -> tuple[int, int]:
    """The two keys of §3.4 that come before the score: more words first,
    then the lower rung."""
    return -(hit.covers or 0), find.rung_of(hit.matched_by)


def _wins_a_tie(new: Hit, kept: Hit) -> bool:
    """True when *new* replaces *kept*, two copies of one record that two
    rungs found (HRD-18b review of 2026-11-16, P2-d).

    The copy that holds more words wins, and on a tie the lower rung: the
    order of §3.4 and the text of §3.5 (the planner, FIND-2b, 2026-11-17).
    """
    return _first_in_order(new) < _first_in_order(kept)


def _merge_near(merged: dict[str, list[Hit]], passes: list[dict[str, list[Hit]]],
                order: list[str], per_app: int) -> dict[str, list[Hit]]:
    """*merged* with the hits of *passes* added, with no repeated id (HRD-18b).

    A hit that two passes found keeps the copy of :func:`_wins_a_tie`, in the
    place of its first copy: the copy that holds more words, then the lower
    rung. So a mail from «Sharat» that holds "3D printer" keeps ``near``,
    3 of 3 words, over "the word 3D alone", 2 of 3. Each app's list is cut to
    *per_app* in the same order (§3.4). Pure. No pass gives *merged* itself,
    so an answer with no near ask is the answer of FIND-2, byte for byte.
    """
    if not passes:
        return merged
    out: dict[str, list[Hit]] = {}
    for key in order:
        hits = list(merged.get(key) or [])
        place = {h.id: i for i, h in enumerate(hits)}
        lists = [found.get(key) or [] for found in passes]
        for rank in range(max((len(found) for found in lists), default=0)):
            for found in lists:
                if rank >= len(found):
                    continue
                hit = found[rank]
                if hit.id not in place:
                    place[hit.id] = len(hits)
                    hits.append(hit)
                elif _wins_a_tie(hit, hits[place[hit.id]]):
                    hits[place[hit.id]] = hit
        if len(hits) > per_app:
            # `sorted` is stable, so a tie keeps the order of the passes.
            hits = sorted(hits, key=_first_in_order)
        if key in merged or hits:
            out[key] = hits[:per_app]
    return out


async def _near_step(
    user: UserContext, words: str, words_of: list[str] | None, order: list[str],
    found: dict[str, list[Hit]], per_app: int, *, options: dict[str, Any],
    since: datetime | None, until: float, after_asks: int, miss: bool,
    notes: dict[str, dict[str, Any]] | None = None,
    weighed: list[dict[str, Any]] | None = None,
    looked: dict[str, bool] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, list[Hit]]]]:
    """Rung 3 of the second pass (HRD-18b, ``find_engine.md`` §3.2).

    It runs only with ``FIND_ORGS`` on (*words_of* set), when the first pass
    (*found*) missed (*miss*, D-FIND-4: its best hit holds fewer than all the
    content words), for a query with no operator, and with
    :data:`BROADEN_FLOOR_S` left. Else it gives ``([], [])`` and asks nothing.

    The near lookup over each source the member holds (*order*), for the
    words of :func:`find.near_words`: first the words that no hit of *found*
    holds. Then the asks of :func:`near_asks` to the apps that answered, one
    for each word. When the words alone follow (*after_asks*), the whole step
    takes at most :data:`NEAR_SHARE` of the time left before *until*, so the
    words alone keep the rest (review of 2026-11-16, P2-a). No vector half
    runs. It returns ``near`` for the answer and the stamped hits of each ask.

    FIND-4: *notes* keeps what each source did in the lookup and the asks,
    and *weighed* gets the spellings of :func:`find.weighed`, for the trace.
    *looked* gets one bool for each word of the lookup: true when each near
    source of *order* answered, and no name is the word itself
    (:func:`find.named_itself`). It holds no name, and no line logs it. A word
    with no entry was not looked up, so it proves nothing.
    """
    loop = asyncio.get_running_loop()
    if (not words_of or not miss or bare_words(words) is None
            or until - loop.time() < BROADEN_FLOOR_S):
        return [], []
    asked = list(found)
    started = loop.time()
    if after_asks:
        until = started + (until - started) * NEAR_SHARE
    chosen = find.near_words(words, words_of, find.held(found, words_of, words))
    answered: set[str] = set()
    names = await _near_lookup(user, chosen, order, until, notes, answered) if chosen else {}
    if weighed is not None:
        weighed += find.weighed(chosen, names, words)
    if looked is not None:
        complete = {key for key in order if REGISTRY[key].near is not None} <= answered
        looked.update({word: complete and not find.named_itself(word, names)
                       for word in chosen})
    asks = near_asks(words_of, chosen, names, asked, words) if names else []
    passes: list[dict[str, list[Hit]]] = []
    #: Each word and spelling, and the records that they found, with no repeat.
    counts: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for i, ask in enumerate(asks):
        share = max(0.0, until - loop.time()) / (len(asks) - i)
        extra = dict(options)
        if ask.sender:
            # Email: the mail from the sender that holds the other words.
            extra["sender"] = ask.sender
            extra["sender_words"] = ask.rest
        got, _skipped, _knowledge = await _ask_each(
            user, ask.q, list(ask.keys), per_app, hybrid=False, options=extra,
            since=since, deadline=loop.time() + share, notes=notes,
        )
        typed = find.asked_form(words, ask.word)
        # A spelling that was tried and found nothing still names its word.
        counts.setdefault((typed, ask.spelling), set())
        for key, hits in got.items():
            # Email read the mail of its own best sender, so its hits name it.
            spelt = ask.sender if ask.sender and REGISTRY[key].senders else ask.spelling
            got[key] = [find.stamped(h, words_of, "near", word=typed, as_=spelt) for h in hits]
            counts.setdefault((typed, spelt), set()).update((key, h.id) for h in got[key])
        passes.append(got)
    report = [{"word": typed, "as": spelling, "hits": len(records)}
              for (typed, spelling), records in counts.items()]
    _events.info(
        "search.company.near", words=len(chosen), sources=len(names), asks=len(asks),
        hits=sum(len(records) for records in counts.values()),
        ms=round((loop.time() - started) * 1000),
    )
    return report, passes


# ── Rung 4: related records (FIND-3) ────────────────────────────────────────

async def _ask_sources(
    user: UserContext, refs: list[str], until: float, *, opening: bool,
    notes: dict[str, dict[str, Any]] | None = None,
) -> list[Any]:
    """Ask each source that can ``related`` (or ``open``, with *opening*)
    for its refs of *refs*, at once, before *until* (FIND-3).

    Each read holds one session, so it takes a slot of FIND_SESSIONS, as a
    source does (HRD-4). A source that fails, refuses or runs late gives
    nothing. It is not named in ``skipped``, and the log line holds its key
    and the error type only: no id, no address and no word. *notes* keeps the
    outcome and the time of each read, with no hit (FIND-4): the step counts
    the records it kept.
    """
    loop = asyncio.get_running_loop()
    able = [
        key for key, source in REGISTRY.items()
        if (source.open if opening else source.related) is not None
        and any(find.kind_of(r) in (source.kinds if opening else source.takes) for r in refs)
    ]
    if not able or until - loop.time() <= 0.05:
        return []

    async def one(key: str) -> list[Any]:
        async with _slots():
            started = loop.time()
            left = until - started
            if left <= 0.05:
                find.add_note(notes, key, "timed_out", ran=False)
                return []
            source = REGISTRY[key]
            try:
                got = list(await asyncio.wait_for(
                    source.open_refs(user, refs) if opening else source.related_refs(user, refs),
                    left,
                ))
            except Exception as exc:
                logger.info("search.company related skipped",
                            extra={"source": key, "error": type(exc).__name__})
                find.add_note(notes, key, _failure(exc), ms=_ms_since(loop, started))
                return []
            find.add_note(notes, key, "empty", ms=_ms_since(loop, started))
            return got

    return [item for got in await asyncio.gather(*(one(key) for key in able)) for item in got]


def _printed_chars(hit: Hit) -> int:
    """The characters that the tool prints for one related hit (§7.1)."""
    return (len(hit.title) + len(hit.hint) + len(hit.href) + len(hit.snippet)
            + len(hit.kind) + len(hit.id) + RELATED_LINE_CHARS)


def _within_budget(
    chosen: list[str], picked: dict[str, list[tuple[Hit, str, str | None]]],
    words_of: list[str], *, per_hit: int = 0, most: int = 0,
) -> list[Hit]:
    """The related hits that fit :data:`RELATED_MAX` and
    :data:`RELATED_TOKENS`, each stamped with ``from``, ``edge`` and ``via``.

    The budget takes the first record of each hit, then the second, so each
    hit keeps a place. It stops at the first record that does not fit. The
    list keeps the order of the hits, then of the picks. Pure.
    """
    kept: set[tuple[str, int]] = set()
    chars = 0
    per_hit, most = per_hit or RELATED_PER_HIT, most or RELATED_MAX
    for rank in range(per_hit):
        for ref in chosen:
            mine = picked.get(ref, [])
            if rank >= len(mine):
                continue
            cost = _printed_chars(mine[rank][0])
            if len(kept) >= most or chars + cost > RELATED_TOKENS * 4:
                return _stamp_related(chosen, picked, kept, words_of)
            kept.add((ref, rank))
            chars += cost
    return _stamp_related(chosen, picked, kept, words_of)


def _stamp_related(
    chosen: list[str], picked: dict[str, list[tuple[Hit, str, str | None]]],
    kept: set[tuple[str, int]], words_of: list[str],
) -> list[Hit]:
    """The kept picks in the order of the hits, each matched by ``related``."""
    return [
        find.stamped(hit, words_of, "related", from_=ref, edge=edge, via=via)
        for ref in chosen
        for rank, (hit, edge, via) in enumerate(picked.get(ref, []))
        if (ref, rank) in kept
    ]


#: The kinds that the stored edges never ask for (CI-R1b). See
#: :func:`_stored_edges`.
STORED_SKIP_KINDS = frozenset({"email"})


async def _stored_edges(
    user: UserContext, chosen: list[str], until: float, *, verified: bool,
    failed: list[str] | None = None,
) -> list[Any]:
    """The stored edges of *chosen*, as ``graph.Neighbour`` rows (CI-R1b).

    ``[]`` when ``GRAPH_SEARCH_ORGS`` does not name the org: then no edge is
    read. The kinds asked for are the kinds that some source's ``open`` gives
    to this member, so an edge to any other record takes no place. With
    *verified*, no page is asked. It never raises: a failed or late read gives
    ``[]``, and the log line holds the error type only.

    No ``email`` is asked (:data:`STORED_SKIP_KINDS`). Every stored edge from a
    hit of this step to a mail (``participant``, ``domain_company``) is an
    address or a domain, and the live mail lanes read that same mail in the
    member's own mailboxes. Org-wide mail edges would fill the cap of a busy
    company with mail of other members (review of 2026-11-28, P2).

    The rows are ids only, and no end is checked here. ``_related_step``
    keeps a row only through ``visibility.shown_links`` (KG-31).
    """
    loop = asyncio.get_running_loop()
    try:
        from gateway.kb_entities import graph

        if not graph.search_allowed(user.organization_id):
            return []
    except Exception as exc:
        logger.warning("search.company graph skipped", extra={"error": type(exc).__name__})
        return []
    kinds = [kind for source in REGISTRY.values()
             if source.open is not None and source.reaches(user)
             for kind in source.kinds
             if kind not in STORED_SKIP_KINDS and not (verified and kind == "page")]
    nodes = [parts for ref in chosen if (parts := find.split_ref(ref)) is not None]
    left = until - loop.time()
    if not kinds or not nodes or left <= 0.05:
        return []
    async with _slots():
        left = until - loop.time()
        if left <= 0.05:
            return []
        try:
            edges = await asyncio.wait_for(
                graph.neighbour_edges(user, nodes, kinds=kinds), left)
        except Exception as exc:
            logger.warning("search.company graph skipped", extra={"error": type(exc).__name__})
            # The card says that it did not load (KG-7 review). The read runs on
            # each call, edges or none, so the mark tells nothing of a record.
            if failed is not None:
                failed.append("graph")
            return []
    return list(edges)


async def _related_step(
    user: UserContext, shown: list[Hit], words_of: list[str], *,
    since: datetime | None, until: float,
    notes: dict[str, dict[str, Any]] | None = None, verified: bool = False,
    per_hit: int = 0, failed: list[str] | None = None, stopped: list[str] | None = None,
) -> list[Hit]:
    """Rung 4 (FIND-3, ``find_engine.md`` §3.1, §3.2, §4.3 and §6).

    It follows the links of the first :data:`RELATED_HITS` hits of the
    answer (*shown*) that are a deal, lead, contact, person or company:

    1. each source that can ``related`` gives the record links and the keys
       (an address, a web domain) of those hits, from stored ids;
    2. each source opens the linked records. A link to a record that no
       ``open`` returns is dropped, with its keys;
    3. Email gives the mail of the keys that are left, in the mailboxes that
       the member can read, and opens the mails;
    4. each hit keeps at most :data:`RELATED_PER_HIT` records that are not a
       hit of the answer, the answer at most :data:`RELATED_MAX` and
       :data:`RELATED_TOKENS`. A record stamped before ``after`` is dropped.

    A ref that no ``open`` returns is dropped before the cut, so it leaves no
    trace (``knowledge_graph.md`` §6). Each read stops at *until*. What
    finished answers, with no error and no claim. It never changes the hits,
    ``near`` or ``broadened``. The log line holds counts and a time only.
    *notes* keeps what each source did, and the records it gave (FIND-4).
    """
    loop = asyncio.get_running_loop()
    started = loop.time()
    chosen = find.related_chosen(shown, RELATED_HITS)
    if not chosen or until - started < BROADEN_FLOOR_S:
        return []
    triples, stored = await asyncio.gather(
        _ask_sources(user, chosen, until, opening=False, notes=notes),
        _stored_edges(user, chosen, until, verified=verified, failed=failed))
    links, keys = find.sort_links(chosen, triples)
    live = {ref for owner in chosen for _e, ref in links[owner]}
    pairs = [ends[:2] for e in stored if (ends := visibility.link_ends(e)) is not None]
    find.add_stored(chosen, links, pairs)
    linked = list(dict.fromkeys(ref for owner in chosen for _e, ref in links[owner]))
    # A ref that only a stored edge gives opens with no note, so the trace of
    # explain never shows that a hidden record exists (review P1). A record
    # that survives still gets its "ok" note below.
    shown_live, stored_only = await asyncio.gather(
        _ask_sources(user, [r for r in linked if r in live], until, opening=True, notes=notes),
        _ask_sources(user, [r for r in linked if r not in live], until,
                     opening=True, notes=None),
    )
    records = [*shown_live, *stored_only]
    opened_refs = {find.ref_of(h) for h in records}
    # KG-31 (knowledge_graph.md §13.5): a stored link stays only when the
    # member opened both ends, and never when it is AMBIGUOUS. The one rule is
    # visibility.shown_links. The chosen hits are the member's own answer,
    # opened through their apps. A live link stays under find.only_opened.
    kept = {e[:2] for link in visibility.shown_links(
        stored, opened_refs | set(chosen), visibility.evidence_of(records))
            if (e := visibility.link_ends(link)) is not None}
    hidden = {p for p in pairs if p not in kept and p[1] not in live}
    links = {owner: [(e, r) for e, r in mine if (owner, r) not in hidden]
             for owner, mine in links.items()}
    links, keys = find.only_opened(chosen, links, keys, opened_refs)
    asked_keys = find.key_refs(chosen, links, keys)
    mail = find.sort_mail(asked_keys, await _ask_sources(
        user, asked_keys, until, opening=False, notes=notes))
    mails = list(dict.fromkeys(ref for key in asked_keys for _e, ref in mail.get(key, [])))
    opened = {find.ref_of(h): h for h in [
        *records, *await _ask_sources(user, mails, until, opening=True, notes=notes)]}
    picked = find.pick_related(
        chosen, {ref: find.lanes(ref, links, keys, mail) for ref in chosen}, opened,
        {ref for h in shown for ref in find.same_refs(h)}, per_hit or RELATED_PER_HIT,
        lambda hit: since is None or _kept(hit, since),
    )
    related = _within_budget(chosen, picked, words_of, per_hit=per_hit, most=per_hit)
    if stopped is not None:
        # KG-7: the picks stopped at the cap of a hit, or the token budget cut
        # some picks. Either way more may exist. Opened records only.
        cap = per_hit or RELATED_PER_HIT
        took = sum(len(mine) for mine in picked.values())
        if took > len(related) or any(len(mine) >= cap for mine in picked.values()):
            stopped.append("cut")
    for app in dict.fromkeys(h.app for h in related):
        find.add_note(notes, app, "ok", hits=sum(1 for h in related if h.app == app))
    _events.info("search.company.related", hits=len(chosen), related=len(related),
                 ms=round((loop.time() - started) * 1000))
    return related


async def card_related(
    user: UserContext, anchor: Hit, words_of: list[str],
) -> tuple[list[Hit], bool, bool]:
    """The related records of one record, for the card of ``resolve_name``
    (KG-7, D-FIND-3, ``knowledge_graph.md`` §9.1).

    It is rung 4 on the one record: the live joins and, with
    ``GRAPH_SEARCH_ORGS``, the stored edges. Each record is opened through
    its app as the member, as in the search, so a hidden record leaves no
    trace. At most :data:`CARD_PER_HIT`, inside :data:`RELATED_TOKENS` and
    :data:`CARD_BUDGET_S`. No chat model runs.

    It also gives True when the step loaded in full: no source of the live
    links failed or ran out of time, and time was left at the end. A stored
    neighbour that failed to open is not counted, because it has no note.

    The third value is True when the cap of the card or the token budget cut
    the records, so more may exist (verifier review).
    """
    loop = asyncio.get_running_loop()
    until = loop.time() + CARD_BUDGET_S
    notes: dict[str, dict[str, Any]] = {}
    graph_failed: list[str] = []
    stopped: list[str] = []
    hits = await _related_step(user, [anchor], words_of, since=None, until=until,
                               notes=notes, per_hit=CARD_PER_HIT, failed=graph_failed,
                               stopped=stopped)
    late = loop.time() >= until - BROADEN_FLOOR_S
    failed = any(n.get("outcome") in ("timed_out", "failed") for n in notes.values())
    return hits, not (late or failed or graph_failed), bool(stopped)


async def _add_related(
    answer: dict[str, Any], user: UserContext, shown: list[Hit], words_of: list[str], *,
    since: datetime | None, until: float,
    notes: dict[str, dict[str, Any]] | None = None, verified: bool = False,
) -> None:
    """Put the hits of :func:`_related_step` in ``answer["related"]``. With
    none, the answer gets no ``related`` key (FIND-3)."""
    related = await _related_step(user, shown, words_of, since=since, until=until,
                                  notes=notes, verified=verified)
    if related:
        answer["related"] = [h.as_dict(stamp=True, find=True) for h in related]


# ── The honest zero and the explain trace (FIND-4) ──────────────────────────

@dataclass
class _Ladder:
    """What the rungs of one search did (FIND-4): the notes of each source in
    each rung (:func:`find.add_note`), the ms of each rung, and the near
    spellings that the lookup weighed. It holds counts, keys and the near
    words that the member typed, and nothing else. The route fills it on each
    path, and only the path of ``FIND_ORGS`` reads it."""

    #: The explain mode of §3.7: set only with the flag on.
    explain: bool = False
    notes: dict[str, dict[str, dict[str, Any]]] = field(
        default_factory=lambda: {rung: {} for rung in find.TRACE_RUNGS})
    ms: dict[str, int] = field(default_factory=lambda: dict.fromkeys(find.TRACE_RUNGS, 0))
    weighed: list[dict[str, Any]] = field(default_factory=list)
    #: For each word of the near lookup: true when the lookup was complete
    #: and gave no name of the word itself (review round 3). No name.
    looked: dict[str, bool] = field(default_factory=dict)

    def skip_reasons(self, skipped: list[str]) -> dict[str, str]:
        """The reason of each app of the first pass's *skipped*."""
        first = self.notes[find.TRACE_RUNGS[0]]
        return {key: first[key]["outcome"] for key in skipped
                if first.get(key, {}).get("outcome") in find.SKIP_REASONS}


async def _find_tail(
    answer: dict[str, Any], user: UserContext, ladder: _Ladder, *, shown: list[Hit],
    found: dict[str, list[Hit]], words_of: list[str], skipped: list[str],
    answered: list[str], limited: bool, hybrid: bool, since: datetime | None, until: float,
    near: list[dict[str, Any]], first_zero: bool, chat_asked: bool = False,
    verified: bool = False,
) -> dict[str, Any]:
    """The end of an answer with ``FIND_ORGS`` on: rung 4 (FIND-3), then the
    log line, and the honest zero or the trace (FIND-4).

    *chat_asked* is true when this search asked the ``chat`` source (HRD-21).
    Only then does "Where else" leave out the line of the past chats.

    FIND-3: rung 4 runs after every other pass, so a related record never
    counts in the hits, the coverage, ``near`` or ``broadened``. The log line
    holds the hits, the ms of each rung, ``miss`` (the miss of D-FIND-4 on
    the hits of the final answer) and ``explain``, so the zero rate can leave
    out an explain call. It holds no word, no name and no id (§3.7).

    ``held`` of *near* and ``none_has_all`` use one proof
    (:func:`find.proves_absence`). It reads the text of every hit and every
    related record, so both are set after rung 4 (FIND-4 review round 3).
    Both read one map of declarations (:func:`_declared`, FIND-4b).
    """
    loop = asyncio.get_running_loop()
    started = loop.time()
    await _add_related(answer, user, shown, words_of, since=since, until=until,
                       notes=ladder.notes["related"], verified=verified)
    ladder.ms["related"] = _ms_since(loop, started)
    why = ladder.skip_reasons(skipped)
    # The miss of the FINAL answer: every hit, a past chat too (HRD-21). A past
    # chat holds every word (`find.stamp_first`), so it makes no miss. The
    # trigger of pass 2 read the records only (`company_search`).
    miss = bool(find.missed(found, words_of))
    _events.info(
        "search.company.ladder", hits=len(shown), exact_ms=ladder.ms["exact"],
        word_ms=ladder.ms["word"], near_ms=ladder.ms["near"],
        related_ms=ladder.ms["related"], miss=miss, explain=ladder.explain,
    )
    if ladder.explain:
        return _explained(answer, user, skipped, why, hybrid, ladder)
    shown_text = find.shown_texts(found, answer.get("related"))
    declared = _declared(user, answered, chat_answered=find.CHAT_KEY in found)
    if near:
        answer["near"] = find.near_report(
            near, found, answer.get("broadened"), query=answer["query"],
            first_zero=first_zero, skipped=skipped, limited=limited,
            related=answer.get("related"), looked=ladder.looked, declared=declared)
    answer["skipped_why"] = why
    answer["none_has_all"] = _none_has_all(
        user, answer["query"], answered, skipped, answer.get("broadened"), limited=limited,
        miss=miss, shown=shown_text, looked=ladder.looked, declared=declared)
    if not shown and not answer.get("related"):
        answer["where_else"] = find.where_else(
            skipped, why, chat_named=chat_asked, not_open=_not_open(user))
    return answer


def _none_has_all(user: UserContext, words: str, answered: list[str], skipped: list[str],
                  broadened: list[dict[str, Any]] | None, *, limited: bool, miss: bool,
                  shown: list[str], looked: dict[str, bool] | None,
                  declared: dict[str, bool] | None) -> bool:
    """True only with proof that no record the member can open holds all the
    words (``find_engine.md`` §3.6, FIND-4).

    The proof is :func:`find.word_absent`: one word, searched alone in each
    app that answered, found nothing, nothing was skipped or limited, and the
    word passes :func:`find.proves_absence`. That is, each app that answered
    declares ``Source.proves_absence`` (*declared*, FIND-4b), the member
    typed the word as it folds, no hit and no related record shows it
    (*shown*), and the near lookup gave no name of the word itself
    (*looked*). An app that is open to the member must have answered, and the
    query has no operator. A low ``covers`` is no proof, and a first pass
    with no hit is no proof either, because People matches the whole query as
    one phrase.

    The answer must also *miss* (FIND-4 review, P1): no hit shows every word.
    """
    return bool(
        miss and bare_words(words) is not None
        and any(REGISTRY[key].reaches(user) for key in answered)
        and find.word_absent(broadened, query=words, skipped=skipped, limited=limited,
                             shown=shown, looked=looked, declared=declared)
    )


def _declared(user: UserContext, answered: list[str], *,
              chat_answered: bool) -> dict[str, bool]:
    """``Source.proves_absence`` of each app that answered the first pass
    (FIND-4b, ``find_engine.md`` §3.6), from :data:`REGISTRY`. The past chats
    count when they answered (*chat_answered*). ``find.proves_absence`` needs
    ``True`` from each one.

    An app whose switch is closed for the member is left out. It reads no
    record that the member can open, and the answer does not name it as
    searched. So a dark Studio changes no answer. A key that is not in
    :data:`REGISTRY` declares nothing. The map holds app keys and bools only,
    and no line logs it.
    """
    out: dict[str, bool] = {}
    for key in [*answered, *([find.CHAT_KEY] if chat_answered else [])]:
        source = REGISTRY.get(key)
        if source is None:
            out[key] = False
        elif source.reaches(user):
            out[key] = source.proves_absence is True
    return out


def _not_open(user: UserContext) -> list[str]:
    """The apps that are not open to the member, for "Where else" (FIND-4).

    A source that was never open (a dark ``studio``, :func:`_never_open`) is
    not named, so a member who holds ``feature:studio`` reads the same lines
    as one who does not. The past chats have their own line (``past_chats``,
    HRD-21), so ``chat`` is never named here."""
    return [key for key in _searched_keys()
            if key != find.CHAT_KEY and not REGISTRY[key].reaches(user)
            and not _never_open(user, key)]


#: The most characters of ``current_chat`` (HRD-21): the cap of the chat
#: tool's own read of its thread (``acb_skills.company_search_tools``).
CURRENT_CHAT_MAX = 200


def _chat_current(user: UserContext, current_chat: str | None, words: str) -> str | None:
    """The id of the chat that the search runs in, when the route asks the
    ``chat`` source, else ``None`` (HRD-21, ``find_engine.md`` §6, D-FIND-5).

    The route asks the source only when its switch is open for the member
    (``Source.reaches``: ``feature:chat`` and ``CHAT_SEARCH_ORGS``) and the
    request names the current chat, in at most :data:`CURRENT_CHAT_MAX`
    characters. So a closed switch reads no value of the parameter, and with
    no current chat no past chat shows (fail closed). The id only takes a
    chat away: it never names a chat to read, a member or an org.

    The query must also give the words that a past chat can prove
    (``find.chat_words``, the ONE rule that the reader reads too, review
    P2-2). With none, or more than ``find.CHAT_MAX_WORDS``, the source is not
    asked. So it is not in ``searched``, "Where else" names the past chats,
    and rung 6 of the trace reads ``closed``.
    """
    source = REGISTRY.get(find.CHAT_KEY)
    if source is None or not source.reaches(user):
        return None
    here = (current_chat or "").strip()
    if not here or len(here) > CURRENT_CHAT_MAX:
        return None
    if find.chat_words(words) is None:
        return None
    return here


def _options(recency: bool, since: datetime | None, current: str | None) -> dict[str, Any]:
    """The options of each ask. Off, none, as before CX-1. *current* goes to
    the ``chat`` source only when the route asks it (HRD-21). A source that
    does not declare an option ignores it. Pure."""
    options: dict[str, Any] = {"after": since, "reviewed": True} if recency else {}
    if current is not None:
        options["current"] = current
    return options


def _rejoined(found: dict[str, list[Hit]], past: list[Hit] | None) -> dict[str, list[Hit]]:
    """*found* with the past chats of pass 1 again, when the route asked them
    (HRD-21). ``None`` leaves *found* as it is. Pure."""
    if past is None:
        return found
    return {**found, find.CHAT_KEY: past}


def _flags_off(user: UserContext, hybrid: bool) -> list[str]:
    """The names of ``find.FLAGS`` that are off for the member's org, from
    each flag's own reader (§3.7). *hybrid* is the answer of
    :func:`_meaning_allowed`."""
    on = {
        "KNOWLEDGE_EMBED": hybrid,
        "EMAIL_SEMANTIC_SEARCH_ENABLED": email_meaning_on(),
        "CHAT_SEARCH_ORGS": find.chat_search_named(user.organization_id),
    }
    return [name for name in find.FLAGS if not on[name]]


def _explained(answer: dict[str, Any], user: UserContext, skipped: list[str],
               why: dict[str, str], hybrid: bool, ladder: _Ladder) -> dict[str, Any]:
    """The answer of the explain mode (``find_engine.md`` §3.7, FIND-4).

    No hit and no related record: the trace takes their place. The trace
    holds a row for each rung and source, the near spellings that the lookup
    weighed, the outcome of the embed and the flags that are off. It holds no
    title, no snippet, no id, no link and no word of the query but the near
    words that the member typed.
    """
    closed = {key for key in _searched_keys() if not REGISTRY[key].reaches(user)}
    return {
        "query": answer["query"],
        "hits": [],
        "searched": answer["searched"],
        "skipped": skipped,
        "skipped_why": why,
        "meaning": answer["meaning"],
        "trace": {
            "rungs": find.trace_rows(ladder.notes, _searched_keys(), closed),
            "near": ladder.weighed,
            "meaning": answer["meaning"],
            "flags_off": _flags_off(user, hybrid),
        },
    }


@router.get("/company")
async def company_search(
    q: str = Query(..., min_length=MIN_CHARS, max_length=MAX_CHARS),
    apps: str | None = Query(None, max_length=200),
    k: int = Query(DEFAULT_K, ge=1, le=MAX_K),
    user: UserContext = Depends(get_current_user),
    # A plain default: FastAPI checks nothing on it, so with the flag off no
    # value is refused, and a direct call that leaves it out gets None.
    after: str | None = None,
    # KB-AI-4. A plain default, read only with the flag on, as `after`. Set,
    # Knowledge answers pages with an owner and a review date in the future.
    verified: bool = False,
    # FIND-4. A plain default, read only with FIND_ORGS on. Set, each rung
    # runs, and the answer is the trace of §3.7 with no hit.
    explain: bool = False,
    # HRD-21. A plain default, read only when the `chat` source is open for
    # the member: the id of the chat that the search runs in. It only takes
    # that chat away from the past chats (D-FIND-5).
    current_chat: str | None = None,
    # KB-9a. FastAPI gives the route's own tasks, never a request value. A
    # direct call that leaves it out gets None and records no gap.
    background: BackgroundTasks = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Records that match the words, from every app this member holds."""
    if not user.email:
        raise HTTPException(status_code=401, detail="Authentication required")
    words = " ".join((q or "").split())
    if not MIN_CHARS <= len(words) <= MAX_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"Give {MIN_CHARS} to {MAX_CHARS} characters to find.",
        )
    per_app = max(1, min(int(k), MAX_K))
    # HRD-21: the past chats are asked only with their switch open, the
    # current chat named and words that a chat can prove. Else the source is
    # not asked at all, so the answer is the one of before HRD-21, byte for byte.
    current = _chat_current(user, current_chat, words)
    # An app the member does not hold is not asked, and it is not "skipped":
    # the member has no such app. Each source checks the feature again.
    # KG-8 (D124.1, MCP-Q7): an outside agent asks only the apps that its
    # scopes open, so a closed app is never read. `apps` only sorts.
    order = [key for key in _order(apps, user) if holds(user, REGISTRY[key].feature)
             and (key != find.CHAT_KEY or current is not None)
             and not agent_closed(user, key)]
    # KG-8 (AD-11): an outside agent's words are never embedded. Branch 0
    # binds no member to bill, and the door makes no model call.
    agent = getattr(user, "agent", None) is not None
    hybrid = _meaning_allowed(user) and not agent
    recency = recency_enabled()
    # Off, `after` is not read at all, as before CX-1.
    since = _after(after) if recency else None
    options = _options(recency, since, current)
    if recency:
        turn_vector.begin_turn()
    only_verified = bool(recency and verified)
    if only_verified:
        options["verified_only"] = True
    # FIND-2: with the flag on, each hit says how it matched. It acts only with
    # CONTEXT_RECENCY on, so the flag-off answer below is untouched.
    find_on = bool(recency and find.find_allowed(user.organization_id))
    # FIND-4: `explain` is read only with the flag on. The notes of the rungs
    # reach the answer and the log line only with the flag on.
    ladder = _Ladder(explain=bool(find_on and explain))

    loop = asyncio.get_running_loop()
    began = loop.time()
    deadline = began + TOTAL_BUDGET_S
    # KG-8: an outside agent's words are never embedded, so it asks no meaning.
    meaning_keys = _meaning_keys(user, order, hybrid) if recency and not agent else []
    # KB-9a: `knowledge_hits` is the hits Knowledge answered, before
    # `after` filters them. None when the route did not ask Knowledge,
    # or Knowledge failed.
    found, skipped, knowledge_hits, meaning, meaning_why = await _pass_one(
        user, words, order, per_app, meaning_keys=meaning_keys, hybrid=hybrid,
        recency=recency, options=options, since=since, deadline=deadline,
        notes=ladder.notes["exact"],
    )
    ladder.ms["exact"] = _ms_since(loop, began)

    # A filtered search that finds nothing says nothing about a gap (KB-AI-4).
    # An explain call asks the same words again for its trace, so it gets no
    # task list and records no second gap (FIND-4).
    # KG-8: an outside agent's search writes no gap row. A read writes nothing.
    _note_gap(None if ladder.explain or agent else background, user, words,
              None if only_verified else knowledge_hits)

    words_of = find.content_words(words) if find_on else None
    if words_of is not None:
        # HRD-21: a past chat matched by rung 6, `chat`, and holds every word
        # (its search proved them, its printed text need not show them). Every
        # other pass-1 hit matched by rung 1, counted on its printed text. A
        # stamp keeps its lower rung, so this comes first.
        found = {key: [find.stamp_first(key, h, words_of) for h in hits]
                 for key, hits in found.items()}
    if not recency:
        return {
            "query": words,
            "hits": [h.as_dict() for h in _interleave(order, found)],
            "skipped": skipped,
        }
    # HRD-21: rung 6 answers in pass 1 only (`find_engine.md` §3.1). The past
    # chats take no part in the miss rule of pass 2, the words alone or the
    # near step: the `miss` below reads the RECORDS only, so a chat that holds
    # every word never stops the search for the records. The chats join the
    # merge below. The `miss` of the log line (`_find_tail`) reads the final
    # answer, chats too, so a chat with every word makes no miss there.
    past = found.pop(find.CHAT_KEY, None)
    # KR-ZERO: every app that answered found nothing. Ask again, each word alone.
    # With FIND_ORGS on, the miss of D-FIND-4 (§3.3): the best hit holds fewer
    # than all the content words, so a hit of 1 word of 3 asks again too.
    broadened: list[dict[str, Any]] | None = None
    first_zero = not any(found.values())
    #: The apps that answered the first pass (FIND-4).
    answered = list(found)
    # FIND-4: the explain mode runs each rung, with no early stop.
    miss = _missed(found, words_of, words) or ladder.explain
    alone = alone_words(words) if miss else []
    if words_of is not None and alone:
        # The fold of §3.3: "Sharath's" is searched as "sharath".
        alone = words_of
    until = min(loop.time() + BROADEN_BUDGET_S, began + ANSWER_CAP_S)
    # HRD-18b: rung 3 on a miss, with FIND_ORGS on. Its asks run before the
    # words alone, and share the time of the second pass with them.
    started = loop.time()
    near, near_passes = await _near_step(
        user, words, words_of, order, found, per_app, options=options,
        since=since, until=until, after_asks=len(alone), miss=miss,
        notes=ladder.notes["near"], weighed=ladder.weighed, looked=ladder.looked,
    )
    ladder.ms["near"] = _ms_since(loop, started)
    if alone and until - loop.time() >= BROADEN_FLOOR_S:
        started = loop.time()
        broadened, wide = await _broaden(
            user, alone, list(found), per_app, options=options, since=since, until=until,
            tag=words_of, notes=ladder.notes["word"], query=words,
        )
        # Off, the words alone answer, as in KR-ZERO. On, a first pass that
        # missed may hold hits, and they stay, each at its lower rung.
        found = _keep_first(found, wide, words_of, order, per_app)
        _events.info(
            "search.company.broaden", words=len(alone),
            hits=sum(len(hits) for hits in wide.values()),
            ms=round((loop.time() - started) * 1000),
        )
        ladder.ms["word"] = _ms_since(loop, started)
    found = _rejoined(_merge_near(found, near_passes, order, per_app), past)
    now = datetime.now(UTC)
    shown = by_fusion(order, found, now, covered=words_of is not None)
    answer: dict[str, Any] = {
        "query": words,
        "hits": [h.as_dict(stamp=True, find=words_of is not None) for h in shown],
        "searched": [key for key in order if key in found and REGISTRY[key].reaches(user)],
        "skipped": skipped,
        "meaning": meaning,
    }
    if meaning_why:
        # Task 6027: the source whose read by meaning did not answer, while
        # `meaning` can read `ran` for another source.
        answer["meaning_why"] = meaning_why
    if broadened is not None:
        answer["broadened"] = broadened
    limited = since is not None or only_verified
    if near:
        # The key keeps its place. `_find_tail` sets `held` after rung 4, so a
        # related record that shows a word counts too (FIND-4 review round 3).
        answer["near"] = near
    if words_of is None:
        return answer
    return await _find_tail(
        answer, user, ladder, shown=shown, found=found, words_of=words_of, skipped=skipped,
        answered=answered, limited=limited, hybrid=hybrid, since=since,
        until=min(loop.time() + RELATED_BUDGET_S, began + ANSWER_CAP_S),
        near=near, first_zero=first_zero, chat_asked=current is not None,
        verified=only_verified,
    )
