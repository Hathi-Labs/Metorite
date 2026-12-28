"""Mem0 episodic memory client — stores and retrieves facts across THREE scopes.

Scopes (all live in the one ``mem0_memories`` pgvector collection, separated by
Mem0's ``user_id`` field which we repurpose as a scope key):

- **user**  — ``user_id = "<email>"``          — facts about one human. Private to them.
- **agent** — ``user_id = "agent:<name>"``      — facts an agent learns, shared across
              EVERY user who talks to that agent (cross-user agent memory).
- **org**   — ``user_id = "org:<organization id>"`` — the memory of one organization
              that every agent of it can read and write (KG-9). The old
              ``org:global`` key held every organization at once.

We key scopes through ``user_id`` (not Mem0's ``agent_id``) because Mem0's
search/get_all reliably filter on ``user_id`` and do NOT filter on ``agent_id`` —
so the scope key must ride the field that actually filters. ``scope_key()`` builds
the key; ``AGENT_SCOPE_PREFIX`` / ``ORG_SCOPE_KEY`` are the reserved namespaces.

Design:
- Backend: Postgres + pgvector (reuses the existing Metorite Postgres;
  Mem0 creates its own 'mem0_memories' collection automatically).
- LLM for extraction: the gateway /v1 on ``tier-fast``, through
  ``acb_llm.attribution.attributed_openai_sync``.
- Embedding: the AI Router on ``tier-embed``, in process, through
  ``acb_llm.routed.embed_on_router_sync``. 1536 dimensions.
- 🔴 One Mem0 client serves the whole process, so no member is ever on it. Each
  request takes the member and its signed proof from the run context of the
  caller (PLN-6c). The scope key (``user_id``) says whose facts a row holds. It
  never says who asks. Fence: ``tests/unit/test_memory_calls_send_proof.py``.
- Graceful degradation: if MEM0_ENABLED=false or Postgres is unavailable,
  every function returns empty results — agents work normally.

Typical usage:
    context = await get_memory_context("user@fracktal.in", "status of deals")
    ctx = await get_scoped_context(scope_key(agent="sales"), "delhi pipeline")
    asyncio.create_task(add_memories_background("user@fracktal.in", messages))
"""
from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.dsn import parse_postgres_dsn

from acb_memory.compartments import (
    AGENT_SCOPE_PREFIX,
    ORG_SCOPE_KEY,
    ORG_SCOPE_PREFIX,
    org_scope_key,
    PREFS_SCOPE_PREFIX,
    ROOM_SCOPE_PREFIX,
    scope_key,
    scope_kind,
)

from ._embed_limit import embed_timeout, search_scope
from ._gateway_env import gateway_only_env
from ._read_faults import note_read_fault
from .tenant_guard import memory_tenancy_ok

_log = get_logger("acb_memory.mem0")


# The scope vocabulary lives in compartments.py — ONE definition, because two
# that can drift is how a partition boundary quietly stops matching itself.
# Re-exported here (see the import above) so every existing
# `from acb_memory.mem0_client import scope_key` keeps working, and named in
# __all__ so the shim reads as deliberate rather than as unused imports.
__all__ = [
    "AGENT_SCOPE_PREFIX",
    "ORG_SCOPE_KEY",
    "ORG_SCOPE_PREFIX",
    "PREFS_SCOPE_PREFIX",
    "ROOM_SCOPE_PREFIX",
    "MemoryClient",
    "add_memories_background",
    "get_memory_client",
    "get_memory_context",
    "get_scoped_context",
    "org_scope",
    "org_scope_key",
    "scope_key",
    "scope_kind",
]


#: The page size of ``MemoryClient.delete_scope``. One read gives at most this
#: many rows, and the method reads again until a read is empty.
DELETE_SCOPE_PAGE = 100

#: The most reads of one ``delete_scope`` call. 1000 pages of 100 rows is
#: 100,000 memories in one scope. Past it the call raises, so a fault fails a
#: test run and does not hang it.
DELETE_SCOPE_MAX_PAGES = 1000


#: The key in the Mem0 config. Mem0 cannot build its two clients without one,
#: and ``_route_as_the_run`` replaces both. It is not a key, so a client that
#: somebody forgets to replace is refused. It never sends the key of the box.
_NO_KEY = "replaced-by-acb-memory"


class _RouterEmbedder:
    """The embedder that Mem0 calls. It takes the place of Mem0's OpenAI one.

    Mem0 calls it on the thread of ``MemoryClient`` (``routed.in_thread``), which
    holds the run context. ``config`` is the config of the embedder that it
    replaces, because the telemetry of Mem0 reads its size.

    ``memory_action`` does not choose the limit: ``_embed_limit`` says why.
    """

    def __init__(self, config: Any) -> None:
        self.config = config

    def embed(self, text: str, memory_action: str | None = None) -> list[float]:
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: list[str], memory_action: str | None = None) -> list[list[float]]:
        from acb_llm.routed import embed_on_router_sync

        return embed_on_router_sync(
            [str(t).replace("\n", " ") for t in texts], timeout=embed_timeout())


def _route_as_the_run(memory: Any, settings: Any) -> Any:
    """Replace the two clients that Mem0 built, so each call names its member.

    The chat model goes to the gateway's ``/v1/chat/completions``. The
    embeddings go to the AI Router in process.

    ⚠️ It raises when Mem0 has no such attribute. A renamed attribute would
    keep the client of Mem0, and each call would then go out with no member.
    """
    from acb_llm.attribution import attributed_openai_sync

    if not hasattr(getattr(memory, "llm", None), "client") or not hasattr(
            memory, "embedding_model"):
        raise RuntimeError("mem0 changed: it holds no llm.client or no embedding_model")
    memory.llm.client = attributed_openai_sync(
        base_url=settings.litellm_base_url.rstrip("/") + "/v1",
        api_key=settings.litellm_master_key,
    )
    memory.embedding_model = _RouterEmbedder(getattr(memory.embedding_model, "config", None))
    return memory


class MemoryClient:
    """Thin wrapper around the mem0ai MemoryClient with lazy initialisation.

    Thread-safe: the underlying MemoryClient is synchronous and the public
    API is fully async (wrapped in a thread).
    """

    def __init__(self) -> None:
        self._client: Any | None = None

    def _get_client(self) -> Any | None:
        """Lazily build and cache the mem0 client.  Returns None when disabled."""
        if self._client is not None:
            return self._client

        settings = get_settings()
        if not getattr(settings, "mem0_enabled", False):
            return None

        try:
            # mem0ai ≥ 2.x: Memory = local/self-hosted (pgvector, SQLite, etc.)
            #                MemoryClient = cloud-hosted Mem0 SaaS — no from_config
            from mem0 import Memory as _Mem0Memory  # noqa: PLC0415

            db_url: str = settings.database_url
            # mem0ai expects plain host/port/dbname pieces, not a SQLAlchemy
            # URL — split through the shared parser (query params tolerated).
            try:
                dsn = parse_postgres_dsn(db_url)
            except RuntimeError:
                _log.warning("mem0.bad_db_url", url=db_url[:40])
                return None

            pg_user, pg_pass = dsn.user, dsn.password
            pg_host, pg_db = dsn.host, dsn.dbname
            pg_port_int = dsn.port

            # Send a tier ALIAS (not a raw provider model) so the gateway routes
            # through its configured tier → provider mapping.  A raw model name
            # the gateway doesn't have in its model_list falls back to OpenRouter
            # (which can be out of credits → 402).  tier-fast is cheap & fast,
            # right for high-volume background fact extraction.
            _llm_model = "tier-fast"

            # No address and no key here: `_route_as_the_run` sets both.
            config: dict[str, Any] = {
                "vector_store": {
                    "provider": "pgvector",
                    "config": {
                        "host": pg_host,
                        "port": pg_port_int,
                        "dbname": pg_db,
                        "user": pg_user,
                        "password": pg_pass,
                        "collection_name": "mem0_memories",
                    },
                },
                "llm": {
                    "provider": "openai",
                    "config": {"model": _llm_model, "api_key": _NO_KEY},
                },
                "embedder": {"provider": "openai", "config": {"api_key": _NO_KEY}},
                "history_db_path": "",
            }

            # Build with provider-override env vars removed, so no client of
            # mem0 takes a vendor key from the environment.  See gateway_only_env.
            with gateway_only_env():
                memory = _Mem0Memory.from_config(config_dict=config)
            self._client = _route_as_the_run(memory, settings)
            _log.info(
                "mem0.client_ready",
                backend="pgvector",
                llm_base_url=settings.litellm_base_url,
                llm_model=_llm_model,
            )
            return self._client

        except ImportError as exc:
            _log.warning(
                "mem0.not_installed",
                hint="pip install mem0ai",
                error=str(exc)[:200],
            )
            return None
        except Exception as exc:  # noqa: BLE001
            note_read_fault("mem0.start", exc)
            _log.warning("mem0.init_failed", error=str(exc)[:200])
            return None

    # ------------------------------------------------------------------
    # Public async API
    # ------------------------------------------------------------------

    async def search(self, user_id: str, query: str, limit: int = 8) -> list[dict]:
        """Return memories relevant to *query* for *user_id*.

        Returns [] on any error (graceful degradation).
        """
        if not await memory_tenancy_ok():
            return []
        client = self._get_client()
        if client is None:
            return []
        try:
            def _sync() -> list[dict]:
                # Memory.search() uses filters dict, not user_id kwarg directly
                results = client.search(
                    query=query,
                    top_k=limit,
                    filters={"user_id": user_id},
                )
                if isinstance(results, dict):
                    return results.get("results", [])
                return list(results) if results else []

            from acb_llm.routed import in_thread

            # The thread copies the context, so the short limit reaches the embedder.
            with search_scope():
                return await in_thread(_sync)
        except Exception as exc:  # noqa: BLE001
            note_read_fault("mem0.search", exc)
            _log.warning("mem0.search_error", error=type(exc).__name__)
            _log.debug("mem0.search_error_text", error=str(exc)[:100])
            return []

    async def add(
        self,
        user_id: str,
        messages: list[dict[str, str]],
        agent_id: str = "orchestrator",
    ) -> None:
        """Extract and persist facts from *messages* for *user_id*.

        Non-blocking — designed to be called in a background task.

        ⚠️ **No SETUP marker of the model reaches Mem0** (WS-54 fix round 5,
        item 2). This is the one write of Mem0: the run-end extraction
        (``add_memories_background``), the scoped helpers and
        ``POST /memory/{scope}/add`` all come through here. So every message
        passes through ``acb_common.setup_markers.redact_tree`` first.
        """
        from acb_common.setup_markers import redact_tree

        messages = redact_tree(messages)
        if not messages or not await memory_tenancy_ok():
            return
        client = self._get_client()
        if client is None or not messages:
            return
        try:
            def _sync() -> None:
                client.add(messages, user_id=user_id, agent_id=agent_id)

            from acb_llm.routed import in_thread

            await in_thread(_sync)
            _log.info("mem0.facts_added", user_id=user_id[:20], msg_count=len(messages))
        except Exception as exc:  # noqa: BLE001
            _log.warning("mem0.add_failed", user_id=user_id[:20], error=str(exc)[:200])

    async def get_all(self, user_id: str) -> list[dict]:
        """Return all stored memories for *user_id* (for the UI memory panel)."""
        if not await memory_tenancy_ok():
            return []
        client = self._get_client()
        if client is None:
            return []
        try:
            def _sync() -> list[dict]:
                # Memory.get_all() uses filters dict, not user_id kwarg directly
                results = client.get_all(filters={"user_id": user_id})
                if isinstance(results, dict):
                    return results.get("results", [])
                return list(results) if results else []

            return await asyncio.to_thread(_sync)
        except Exception as exc:  # noqa: BLE001
            _log.debug("mem0.get_all_error", error=str(exc)[:100])
            return []

    async def scope_ids(self, user_id: str) -> set[str]:
        """The memory ids of one scope, for a delete only.

        KG-9 review. The tenant guard does not gate this read, as it does not
        gate a delete. A refused memory layer must still forget what a member
        asks it to forget, and the delete route needs these ids to check that
        the memory is IN the scope. It gives ids only, never memory text.
        Like ``delete_scope``, it refuses a blank scope and the wildcard.
        Returns an empty set on a Mem0 error.
        """
        scope = user_id.strip() if isinstance(user_id, str) else ""
        if not scope or scope == "*":
            return set()
        client = self._get_client()
        if client is None:
            return set()
        try:
            def _sync() -> set[str]:
                # The same read as ``get_all``, so the route sees the rows
                # that it saw before KG-9.
                page = client.get_all(filters={"user_id": scope})
                rows = page.get("results", []) if isinstance(page, dict) else list(page or [])
                return {str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")}

            return await asyncio.to_thread(_sync)
        except Exception as exc:  # noqa: BLE001
            _log.debug("mem0.scope_ids_error", error=str(exc)[:100])
            return set()

    async def delete(self, memory_id: str) -> None:
        """Delete a single memory by ID."""
        client = self._get_client()
        if client is None:
            return
        try:
            from acb_llm.routed import in_thread

            # Mem0 embeds in a delete too, to find the rows that name the memory.
            await in_thread(lambda: client.delete(memory_id=memory_id))
        except Exception as exc:  # noqa: BLE001
            _log.debug("mem0.delete_error", error=str(exc)[:100])

    async def delete_scope(self, user_id: str) -> int:
        """Delete every memory under one scope key, and return the count.

        WS-17 EM-T8f-1 (MB-17): a disconnect purges the drafting memory of a
        mailbox. ``Memory.get_all`` of mem0ai 2.2.1 returns 20 rows when no
        ``top_k`` is given, so one read does not see the whole scope. This
        method reads one page of ``DELETE_SCOPE_PAGE`` rows, deletes each one,
        and reads again until a read is empty. ``show_expired=True`` makes the
        read include expired rows, so they go too.

        A plain string matches ``user_id`` exactly, so the scope ``a@x#acct:1``
        does not touch ``a@x`` or ``a@x#acct:10``. Two values do NOT match
        exactly, and this method refuses both with ``ValueError`` before any
        call (EM-T8f-1 review, round 1):

        * ``"*"``. The pgvector store of mem0ai 2.2.1 turns it into
          ``payload ? 'user_id'``, which matches every memory of every tenant.
          mem0 trims the value first, so ``" * "`` is the same value.
        * A value that is not a ``str``. ``get_all`` of mem0ai 2.2.1 changes
          it with ``str()`` first (``_validate_and_trim_entity_id``), so a
          dict or a list becomes the text of it. That key is not the scope
          that the caller meant. A purge must name its scope exactly.

        A blank value is refused too. A scope check that is special to one
        caller stays with that caller (``routes/email/memory_purge.py``).

        Unlike ``delete``, this method RAISES on a Mem0 error. A purge that
        fails in silence reads the same as a purge that worked. With Mem0 off
        the answer is 0. A read that gives the same page twice raises
        ``RuntimeError``, so a delete that has no effect cannot loop for ever.
        More than ``DELETE_SCOPE_MAX_PAGES`` reads raise ``RuntimeError`` too,
        so a fault fails a run and does not hang it.
        """
        if not isinstance(user_id, str):
            raise ValueError("delete_scope needs a str scope key")
        scope = user_id.strip()
        if not scope:
            raise ValueError("delete_scope needs a scope key")
        if scope == "*":
            raise ValueError("delete_scope refuses the wildcard scope")
        client = self._get_client()
        if client is None:
            return 0

        def _sync() -> int:
            deleted = 0
            seen: set[tuple[str, ...]] = set()
            for _page in range(DELETE_SCOPE_MAX_PAGES):
                page = client.get_all(
                    filters={"user_id": scope},
                    top_k=DELETE_SCOPE_PAGE,
                    show_expired=True,
                )
                rows = page.get("results", []) if isinstance(page, dict) else list(page or [])
                ids = [str(r["id"]) for r in rows if isinstance(r, dict) and r.get("id")]
                if not ids:
                    return deleted
                batch = tuple(sorted(ids))
                if batch in seen:
                    raise RuntimeError("mem0 delete_scope read the same page twice")
                seen.add(batch)
                for memory_id in ids:
                    client.delete(memory_id=memory_id)
                    deleted += 1
            raise RuntimeError(
                f"mem0 delete_scope read {DELETE_SCOPE_MAX_PAGES} pages and the scope "
                "is not empty")

        from acb_llm.routed import in_thread

        return await in_thread(_sync)


@lru_cache(maxsize=1)
def get_memory_client() -> MemoryClient:
    """Return the singleton MemoryClient."""
    return MemoryClient()


async def get_memory_context(user_id: str, query: str) -> str:
    """Return a formatted memory context string for injection into agent prompts.

    Returns empty string when Mem0 is disabled or no memories match.

    Example output:
        "Past memory (use for continuity):\\n"
        "- Vijay prefers CNTS-stage deal summaries\\n"
        "- Focus on Delhi NCR region for sales prospecting\\n"
    """
    if not user_id:
        return ""
    memories = await get_memory_client().search(user_id, query)
    if not memories:
        return ""
    lines = []
    for m in memories:
        fact = m.get("memory") or m.get("text") or str(m)
        if fact:
            lines.append(f"- {fact.strip()}")
    if not lines:
        return ""
    return "Past memory (use for continuity):\n" + "\n".join(lines)


async def add_memories_background(
    user_id: str,
    messages: list[dict[str, str]],
    agent_id: str = "orchestrator",
) -> None:
    """Fire-and-forget memory extraction.  Safe to call without awaiting.

    Typical usage (in gateway after a run completes):
        asyncio.create_task(add_memories_background(user_id, messages))
    """
    await get_memory_client().add(user_id, messages, agent_id=agent_id)


# ---------------------------------------------------------------------------
# Scoped helpers (agent + org memory)
# ---------------------------------------------------------------------------


def org_scope(organization_id: str | None = None) -> str:
    """The org compartment of this run: ``org:<organization id>``, or ``""``.

    KG-9 step 2. With no *organization_id*, the tenant that this context bound
    (``acb_common.db.current_tenant``) names the org. The request middleware
    and the job runner bind it from the session or the job record, never from
    request input. With no tenant the answer is ``""``, and every helper below
    skips an empty scope. It never falls back to one shared key.
    """
    if not organization_id:
        from acb_common.db import current_tenant

        organization_id = current_tenant()
    return org_scope_key(organization_id)

#
# These are thin, self-labelling wrappers over search/add so the gateway and the
# memory tools read clearly. A scope is just a distinct Mem0 user_id value (see
# scope_key), so all the graceful-degradation and filtering behaviour is shared.


async def get_scoped_context(scope: str, query: str, *, header: str) -> str:
    """Formatted memory block for one scope (agent or org), or "" if empty.

    *scope* is a scope_key() result. *header* labels the block in the prompt
    (e.g. "Agent memory" / "Organisation memory") so the model can tell the
    three memory sources apart.
    """
    if not scope:
        return ""
    memories = await get_memory_client().search(scope, query)
    lines = []
    for m in memories:
        fact = m.get("memory") or m.get("text") or str(m)
        if fact:
            lines.append(f"- {fact.strip()}")
    if not lines:
        return ""
    return f"{header} (shared, use for continuity):\n" + "\n".join(lines)


async def add_scoped_memories(
    scope: str,
    messages: list[dict[str, str]],
    *,
    agent_id: str = "orchestrator",
) -> None:
    """Fire-and-forget fact extraction into an agent/org scope (see scope_key)."""
    if not scope:
        return
    await get_memory_client().add(scope, messages, agent_id=agent_id)


async def get_scoped_all(scope: str) -> list[dict]:
    """All stored memories for a scope (agent/org) — for the memory UI panel."""
    if not scope:
        return []
    return await get_memory_client().get_all(scope)
