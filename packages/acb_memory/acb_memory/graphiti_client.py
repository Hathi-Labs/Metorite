"""Graphiti bi-temporal knowledge graph client.

Design:
- Backend: Neo4j (see infra/docker-compose.yml, service: neo4j).
- Uses graphiti-core to store time-stamped entity facts extracted from
  agent conversations and ingestion events.
- Feature-flagged: GRAPHITI_ENABLED=true required; otherwise every
  function returns gracefully empty results.

What Graphiti adds over the Postgres entity graph:
- *Bi-temporal*: records WHEN a fact was valid AND when it was recorded.
  "Deal X was in Awaiting PO from May 12 to May 28" is queryable.
- *Relationship-aware*: "Contact Rahul is linked to Deal X and Company Y
  and had a meeting where action items were created but not followed up."
- Agents can call search_entity_timeline() to get time-contextualised
  answers that the flat Postgres graph cannot provide.

Episodes are added after each ingestion event (Zoho sync, Gmail webhook,
Gmail ingest) and after each significant agent conversation turn.

KG-9 (task 786). Each episode carries the ``group_id`` of its organization,
``org_<organization id>``, and each search reads that one group. The org id
comes from the caller or from the bound tenant, never from request input. With
no org, a write is skipped and a search answers nothing. The memory tenant
guard (``tenant_guard.py``) keeps the client down while two organizations
exist. Fence: ``tests/unit/test_memory_tenant_guard.py``.

Typical usage in an agent:
    facts = await search_entity_timeline("Rahul Kumar", "deal status")
    # → "2026-05-12: Deal Fracktal-ABC moved to Awaiting PO [Contact: Rahul Kumar]"
    #   "2026-05-28: Follow-up sent by Vijay after 16 days stale"
"""
from __future__ import annotations

import asyncio
import os
import re
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from acb_common import get_logger, get_settings

from ._embed_limit import embed_timeout, search_scope
from ._gateway_env import gateway_only_env
from ._read_faults import note_read_fault
from .tenant_guard import memory_tenancy_ok

_log = get_logger("acb_memory.graphiti")

#: The prefix of the Graphiti group of one organization (KG-9).
GROUP_PREFIX = "org_"

#: The tier of the chat client of Graphiti, and of its reranker.
GRAPH_TIER = "tier-fast"


def graphiti_group_id(organization_id: str | None = None) -> str:
    """The Graphiti ``group_id`` of one organization, or ``""`` with no org.

    With no *organization_id*, the bound tenant names the org. graphiti-core
    takes ASCII letters, digits, ``-`` and ``_`` only, so the id keeps those
    characters only. A UUID keeps all of its characters.
    """
    if not organization_id:
        from acb_common.db import current_tenant

        organization_id = current_tenant()
    org = re.sub(r"[^a-z0-9_-]", "", str(organization_id or "").strip().lower())
    return f"{GROUP_PREFIX}{org}" if org else ""


def router_embedder() -> Any:
    """The embedder of Graphiti: the AI Router, in process, as the run's member.

    PLN-6c (task 6801). Graphiti awaits it on the event loop of the run, so the
    run context gives the member and the proof. ``embed_on_router`` checks that
    each vector has 1536 dimensions. The graph stores the first
    ``embedding_dim`` of them, as the OpenAI embedder of graphiti-core did, so
    a stored vector and a new one keep one size.

    A function, because graphiti-core loads only when Graphiti is on, and
    Graphiti takes only a subclass of its ``EmbedderClient``.
    """
    from acb_llm.routed import embed_on_router
    from graphiti_core.embedder.client import EMBEDDING_DIM, EmbedderClient

    class RouterEmbedder(EmbedderClient):
        async def create(self, input_data: Any) -> list[float]:
            texts = [input_data] if isinstance(input_data, str) else list(input_data)
            return (await self.create_batch(texts[:1]))[0]

        async def create_batch(self, input_data_list: list[str]) -> list[list[float]]:
            vectors = await embed_on_router(list(input_data_list), timeout=embed_timeout())
            return [v[:EMBEDDING_DIM] for v in vectors]

    return RouterEmbedder()


#: Seconds that one graph search may take. A person waits for it. While Neo4j
#: is down, its driver tries again for about 30 s before it raises, and each
#: chat turn that builds its memory block would wait that long.
SEARCH_TIMEOUT_S = 5.0


class GraphitiClient:
    """Thin async wrapper around graphiti-core.Graphiti.

    Lazy-initialises on first use.  Feature-flagged via GRAPHITI_ENABLED.
    All methods return gracefully empty results when disabled.
    """

    def __init__(self) -> None:
        self._graphiti: Any | None = None
        self._init_attempted = False
        self._lock: asyncio.Lock | None = None
        self._lock_loop: Any = None

    def _start_lock(self) -> asyncio.Lock:
        """One start at a time, on this event loop (KG-9 review)."""
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock, self._lock_loop = asyncio.Lock(), loop
        return self._lock

    async def _get_graphiti(self) -> Any | None:
        """Lazily initialise and return the Graphiti instance.

        The guard check awaits, so two first calls can overlap. The lock lets
        one of them start the client. The other waits, and then reads the
        result of the first.
        """
        if self._init_attempted:
            return self._graphiti
        async with self._start_lock():
            if self._init_attempted:
                return self._graphiti
            return await self._start()

    async def _start(self) -> Any | None:
        """Start Graphiti once. The caller holds the start lock."""
        settings = get_settings()
        if not getattr(settings, "graphiti_enabled", False):
            self._init_attempted = True
            return None
        # KG-9: no start while two organizations exist. A refusal does not
        # mark the start as tried, so a later call asks the guard again.
        if not await memory_tenancy_ok():
            return None
        self._init_attempted = True

        neo4j_url: str = getattr(settings, "neo4j_url", "bolt://localhost:7687")
        neo4j_user: str = getattr(settings, "neo4j_user", "neo4j")
        neo4j_password: str = getattr(settings, "neo4j_password", "")
        litellm_url: str = settings.litellm_base_url
        litellm_key: str = settings.litellm_master_key

        if not neo4j_password:
            _log.warning("graphiti.no_neo4j_password", hint="Set NEO4J_PASSWORD in .env")
            return None

        try:
            from graphiti_core import Graphiti
            from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient
            from graphiti_core.llm_client.config import LLMConfig
            from graphiti_core.llm_client.openai_client import (
                OpenAIClient as _GOpenAI,
            )

            # The chat model goes through the gateway /v1, so no separate API key
            # or model config is needed.  The embeddings go to the Router in
            # process (`router_embedder`).
            #
            # Build the OpenAI client with provider-override env vars removed
            # (OPENROUTER_API_KEY etc.) so graphiti-core honours the base_url we
            # pass instead of diverting to OpenRouter and rejecting the
            # ``tier-fast`` alias — the same hijack mem0 hit.  See gateway_only_env.
            with gateway_only_env():
                # H-152: `attributed_openai` stamps each request with the
                # run's member from the run context. A bare AsyncOpenAI sent
                # the LLM key and nothing else, so every extraction reached
                # the Router with no member, which the per-box deployment key
                # refuses. Fence: tests/unit/test_background_ai_member.py.
                from acb_llm.attribution import attributed_openai

                openai_client = attributed_openai(
                    api_key=litellm_key,
                    base_url=litellm_url,
                )
                llm_client = _GOpenAI(
                    config=LLMConfig(
                        api_key=litellm_key,
                        model=GRAPH_TIER,
                        base_url=litellm_url,
                    ),
                    client=openai_client,
                )

            self._graphiti = Graphiti(
                neo4j_url,
                neo4j_user,
                neo4j_password,
                llm_client=llm_client,
                embedder=router_embedder(),
                # With none, Graphiti builds an OpenAI client from
                # OPENAI_API_KEY. No key, and Graphiti does not start. A key,
                # and that client calls the vendor outside the Router.
                # ⚠️ `rank` does not work through the Router: it sends
                # `logprobs`, and the Console refuses that field with 422. No
                # search of ours reaches `rank`, because `Graphiti.search` and
                # `add_episode` order their rows with no model (RRF). Do not
                # call `search_` or a `*_CROSS_ENCODER` recipe.
                cross_encoder=OpenAIRerankerClient(
                    config=LLMConfig(model=GRAPH_TIER), client=openai_client),
            )
            await self._graphiti.build_indices_and_constraints()
            _log.info("graphiti.ready", neo4j_url=neo4j_url)
            return self._graphiti

        except ImportError:
            _log.warning(
                "graphiti.not_installed",
                hint="pip install graphiti-core",
            )
            return None
        except Exception as exc:
            note_read_fault("graphiti.start", exc)
            _log.warning("graphiti.init_failed", error=str(exc)[:300])
            return None

    # ------------------------------------------------------------------
    # Public async API
    # ------------------------------------------------------------------

    async def search(
        self,
        query: str,
        center_node_uuid: str | None = None,
        num_results: int = 10,
        organization_id: str | None = None,
    ) -> list[dict]:
        """Semantic + temporal search over the knowledge graph.

        Returns a list of fact dicts: {fact, source, valid_at, created_at}.
        Returns [] when Graphiti is disabled or on any error.

        KG-9: the search reads the group of one organization only. With no
        org, it returns [] and does not search.
        """
        g = await self._get_graphiti()
        if g is None or not await memory_tenancy_ok():
            return []
        group = graphiti_group_id(organization_id)
        if not group:
            _log.info("graphiti.search_skipped_no_tenant")
            return []
        try:
            with search_scope():  # a person waits, so each embedding gets 2 s
                results = await asyncio.wait_for(g.search(
                    query=query,
                    center_node_uuid=center_node_uuid,
                    group_ids=[group],
                    num_results=num_results,
                ), SEARCH_TIMEOUT_S)
            facts = []
            for r in results:
                # graphiti-core returns EdgeResult / NodeResult objects
                fact_text = getattr(r, "fact", None) or getattr(r, "name", str(r))
                valid_at = getattr(r, "valid_at", None) or getattr(r, "created_at", None)
                facts.append(
                    {
                        "fact": str(fact_text),
                        "valid_at": str(valid_at) if valid_at else None,
                        "source": getattr(r, "source_description", None),
                    }
                )
            return facts
        except Exception as exc:
            note_read_fault("graphiti.search", exc)
            _log.warning("graphiti.search_error", error=type(exc).__name__)
            _log.debug("graphiti.search_error_text", error=str(exc)[:100])
            return []

    async def add_episode(
        self,
        name: str,
        content: str,
        source_description: str = "agent_conversation",
        reference_time: datetime | None = None,
        organization_id: str | None = None,
    ) -> None:
        """Add a textual episode (conversation turn, webhook event, ingest fact).

        Graphiti extracts entities and relationships automatically.
        Non-blocking — designed to be called as a background task.

        Args:
            name: Short label, e.g. "Task updated: TASK-123"
            content: Full text content to extract facts from.
            source_description: Origin of the episode.
            reference_time: When the event occurred (defaults to now).
            organization_id: The org of the episode. With none, the bound
                tenant names it. KG-9: the ``group_id`` is the org's group
                (``org_<id>``), never ``default``. With no org, nothing is
                written.

        ⚠️ **No SETUP marker of the model reaches the graph** (WS-54 fix
        round 5, item 2). This is the one write of a Graphiti episode, so the
        name and the content pass through ``acb_common.setup_markers`` first.
        """
        from acb_common.setup_markers import redact

        name = redact(name)
        content = redact(content)
        g = await self._get_graphiti()
        if g is None or not await memory_tenancy_ok():
            return
        group_id = graphiti_group_id(organization_id)
        if not group_id:
            _log.info("graphiti.episode_skipped_no_tenant", name=name[:60])
            return
        # Episode worthiness gate (specs/llm_caching_memory.md Phase 4.2):
        # skip low-signal turns (greetings, status pings, bare confirmations)
        # so the KG doesn't bloat with noise that degrades retrieval quality —
        # which indirectly destabilises the memory block (more noise → different
        # search results → cache misses). Opt-in via GRAPHITI_EPISODE_FILTER=1;
        # conservative (passes anything uncertain), only for conversation turns.
        if (
            os.environ.get("GRAPHITI_EPISODE_FILTER", "0") == "1"
            and source_description == "agent_conversation"
            and not await _is_episode_worthy(content)
        ):
            _log.debug("graphiti.episode_skipped_low_signal", name=name[:60])
            return
        if reference_time is None:
            reference_time = datetime.now(tz=UTC)
        try:
            from graphiti_core.nodes import EpisodeType

            await g.add_episode(
                name=name,
                episode_body=content,
                source=EpisodeType.text,
                source_description=source_description,
                reference_time=reference_time,
                group_id=group_id,
            )
            _log.info(
                "graphiti.episode_added",
                name=name[:60],
                group_id=group_id,
            )
        except Exception as exc:
            _log.warning("graphiti.add_episode_failed", name=name[:60], error=str(exc)[:200])

    async def close(self) -> None:
        """Close the Neo4j connection pool.  Call on shutdown."""
        if self._graphiti is not None:
            try:
                await self._graphiti.close()
            except Exception:
                pass


@lru_cache(maxsize=1)
def get_graphiti_client() -> GraphitiClient:
    """Return the singleton GraphitiClient."""
    return GraphitiClient()


async def search_entity_timeline(entity_name: str, query: str) -> str:
    """Search the bi-temporal KG for time-aware facts about an entity.

    Returns a formatted string for injection into agent prompts.
    Returns empty string when Graphiti is disabled.

    Example:
        "Timeline facts for 'Fracktal-ABC':\\n"
        "- [2026-05-12] Deal moved to Awaiting PO\\n"
        "- [2026-05-28] Follow-up sent after 16 days stale\\n"
    """
    full_query = f"{entity_name} {query}".strip()
    facts = await get_graphiti_client().search(full_query)  # the bound tenant's group
    if not facts:
        return ""
    lines = []
    for f in facts:
        valid_at = f.get("valid_at", "")
        date_prefix = f"[{valid_at[:10]}] " if valid_at else ""
        lines.append(f"- {date_prefix}{f['fact']}")
    header = f"Timeline facts for {entity_name!r}:\n"
    return header + "\n".join(lines)


async def _is_episode_worthy(content: str) -> bool:
    """Return True if *content* is worth recording in the knowledge graph.

    A cheap tier1 gate (specs Phase 4.2): keep exchanges that carry a named
    entity, date, commitment, or decision; drop greetings / status pings /
    bare confirmations. Conservative — returns True on any error or ambiguity
    so the worst case is the pre-filter behaviour (record everything).

    An EMPTY answer is no verdict, so it is uncertain, and the gate records
    the episode (task 1128, repair round 1). It logs a warning, because a
    blank answer means the model could not answer. Dropping the episode would
    lose memory with no sign, for example when a chain step cannot turn
    thinking off.
    """
    text = (content or "").strip()
    if len(text) < 20:
        return False  # too short to carry a durable fact
    try:
        from acb_llm import LLMTier, complete

        verdict = await complete(
            tier=LLMTier.TIER_1,
            temperature=0.0,
            max_tokens=8,
            job="structured",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You gate a knowledge graph. Reply with exactly YES if "
                        "the exchange contains a named entity, date, commitment, "
                        "decision, or fact worth remembering long-term; reply NO "
                        "for greetings, small talk, status pings, or bare "
                        "confirmations. Reply YES or NO only."
                    ),
                },
                {"role": "user", "content": text[:2000]},
            ],
            # Deterministic gate → good candidate for the exact-match cache.
            enable_litellm_cache=True,
        )
        answer = (verdict or "").strip().lower()
        if not answer:
            _log.warning("graphiti.worthiness_gate_empty")
            return True
        return "no" not in answer[:4]
    except Exception as exc:
        _log.debug("graphiti.worthiness_gate_failed", error=str(exc)[:120])
        return True


async def add_episode(
    name: str,
    content: str,
    source_description: str = "agent_conversation",
    reference_time: datetime | None = None,
    organization_id: str | None = None,
) -> None:
    """Module-level shortcut for get_graphiti_client().add_episode(...)."""
    await get_graphiti_client().add_episode(
        name=name,
        content=content,
        source_description=source_description,
        reference_time=reference_time,
        organization_id=organization_id,
    )
