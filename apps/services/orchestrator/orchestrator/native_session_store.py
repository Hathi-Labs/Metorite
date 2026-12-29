"""The native MAF session store (WS-43t2).

Spec: ``project-docs/specs/maf_coding_engine.md`` §15.9. Fence: WS43-F20,
``tests/unit/test_native_session_persistence.py``. Behind
``MAF_NATIVE_SESSIONS`` (default OFF). The executor imports this module only
when the flag is on.

This is the ONE module that reads or writes ``maf_agent_session``. A row holds
the MAF ``AgentSession`` of one native agent in one chat thread, so the next
turn sees the tool calls and the results of the turns before it (H-215).

**One session idiom.** Every read and write opens
``acb_graph.tenant_session(org)`` (§15.9.3). The organization is resolved by
the executor from the run binding (``_current_run_org()``) on the event loop,
BEFORE the ``run_in_executor`` hop, and passed in. ``tenant_session`` is sync
and takes no ambient tenant, so a worker thread could not resolve it.

**The rules.**

1. **The key** is (organization, thread, agent). The session of agent X never
   loads for agent Y.
2. **Dedup.** When a session loads, the run input is the current turn only.
3. **Staleness** (§15.9.4). Both digests hash the ``chat_message`` rows that
   the SERVER kept, never the transcript that the browser sends. At the load,
   the store hashes the rows before the new user turn, through the last user
   row. The rows after that row are the answer of the run that saved the
   session. The fold seals that row, and no route edits it, so it is the
   boundary and not hashed. At the save, the store hashes the rows that came
   before this run's user turn (read at the load), then that turn. So a
   regenerate, an agent switch, an edit or a delete changes the digest.
4. **The browser view check.** A regenerate in ``AgentChat.tsx`` drops the
   last turn and its prompt from the BROWSER only. The server keeps both
   rows, so the server digest cannot see it. So the store also compares the
   last user turns of the browser history with the server rows. A user turn
   holds the same bytes in both copies, because the browser saves the string
   it sends. The check can only turn a hit into a ``digest_drop``.
5. **The room fingerprint** (§15.9.5): a SHA-256 over the room's member set,
   each member's clearance fingerprint, and the instance key of a personal
   agent. The store records the fingerprint that it read at the LOAD, which
   is the room that the run ran in.
6. **Never stored.** The context, the memory and the persona travel by the
   per-run context provider of WS-43t1. The store keeps only the message
   history of the run, and no other session state.
7. **The bounds** (§15.9.6). Before each save, MAF's
   ``TokenBudgetComposedStrategy`` runs over ``ToolResultCompactionStrategy``
   and then ``SlidingWindowStrategy``. ``SummarizationStrategy`` is excluded,
   because it calls a model. A ``session_json`` above
   ``maf_session_max_bytes`` compacts again with half the budget, down to
   :data:`RECOMPACT_FLOOR_TOKENS` (task 5883). One that is still above the
   limit is refused. The tool result strategy is
   :class:`FramedToolResultCompactionStrategy` (task 3849). When MAF's fold
   cuts its text at 4,096 characters, each block of ``acb_skills.untrusted``
   in it stays whole or goes. A load sends each cut fold of the stored
   session through the same repair first (:func:`repair_stored_folds`, task
   4423), so a fold that a save before task 3849 cut gives no open block.
8. **One outcome line per load**: ``hit``, ``no_row``, ``digest_drop`` or
   ``fingerprint_drop``. A load that fails falls back to the text history and
   never fails the run.
9. **No pickle.** ``AgentSession.from_dict`` restores through MAF's state type
   registry only.
10. **The stale mark** (RESUME-4a-1). A continuation on the note path writes
    :data:`STALE_DIGEST` over each session row of its thread before its model runs
    (:func:`mark_stale`). The next load gives ``digest_drop`` with the reason
    ``resume_stale``, and the run reads the text history. The mark makes no
    row, and a run that is not a continuation never sends it.
11. **One failed run saves** (RUN-CEIL-1, task 4718). A run saves only when it
    finished, with one exception: a run that used the credits of one answer
    (``run_errors`` code ``answer_cap``). Its tools all returned, so
    :func:`keep_stopped_run` gives the session what a finished run gives it.
    Each other failure still saves nothing.
12. **A large tool answer keeps its head and a handle** (task 7228), for an org
    of ``CHAT_RESULT_SHRINK_ORGS``. The save shrinks it (:func:`shrink_results`),
    so the turn that asked reads it whole and a later turn does not send it
    again. ``read_tool_result`` reads the rest while the process keeps it.
    An answer of the newest tool call stays whole up to
    :data:`NEWEST_WHOLE_CHARS`, so a confirm turn keeps the proposal it confirms.
    Fence: ``tests/unit/test_session_result_shrink.py``.
"""
from __future__ import annotations

import asyncio
import copy
import functools
import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger, get_settings  # type: ignore[import-untyped, unused-ignore]
from acb_common.pg_text import storable  # type: ignore[import-untyped, unused-ignore]
from acb_common.setup_markers import redact_tree  # type: ignore[import-untyped, unused-ignore]
from agent_framework import (
    GROUP_ANNOTATION_KEY,
    GROUP_TOKEN_COUNT_KEY,
    SUMMARY_OF_GROUP_IDS_KEY,
    AgentResponse,
    AgentSession,
    CharacterEstimatorTokenizer,
    Content,
    InMemoryHistoryProvider,
    Message,
    SlidingWindowStrategy,
    TokenBudgetComposedStrategy,
    ToolResultCompactionStrategy,
    included_messages,
)

_log = get_logger("orchestrator.native_session_store")

#: The four outcomes of a load (§15.9.4). Each load logs exactly one.
HIT = "hit"
NO_ROW = "no_row"
DIGEST_DROP = "digest_drop"
FINGERPRINT_DROP = "fingerprint_drop"
OUTCOMES = (HIT, NO_ROW, DIGEST_DROP, FINGERPRINT_DROP)

#: The ``source_id`` of the per-run history provider. The stored session
#: holds ``state[HISTORY_SOURCE_ID]["messages"]`` and nothing else.
HISTORY_SOURCE_ID = "metorite-native-session"

#: The byte backstop when the setting cannot be read (§15.9.6, 8 MiB).
DEFAULT_MAX_BYTES = 8 * 1024 * 1024

#: The smallest token budget of a save that compacts again for its size
#: (task 5883). It is the history ceiling of every tier before that task.
RECOMPACT_FLOOR_TOKENS = 96_000

#: The most times that one save compacts again for its size (task 5883).
RECOMPACT_TRIES = 4

#: How many of the newest user turns the browser view check compares.
_BROWSER_CHECK_TURNS = 3

#: The group count of the sliding window. The token budget is the bound that
#: binds. The window holds the group count near the text path's 400-message
#: bound (``executor._HISTORY_MAX_MESSAGES``), about 200 turn pairs.
_SLIDING_WINDOW_GROUPS = 200

#: The SQL of one load. Every statement runs in ONE bound transaction, so the
#: rows, the room and the stored session agree.
#: Each chat read also names the organization. RLS is the first lock, and
#: this predicate is the second.
_CHAT_EXISTS_SQL = (
    "SELECT user_id, COALESCE(visibility, 'private') FROM chat_session WHERE id = :tid "
    "AND organization_id = CAST(:org AS uuid)"
)
_PARTICIPANTS_SQL = (
    "SELECT subject FROM chat_session_participant WHERE session_id = :tid"
)
#: Task 2948: the third column is true for a row that the gateway saved as a mid-run
#: steer (``custom_events`` holds ``{"name": "steered"}``, ``routes/agent.py``
#: ``_save_steered_prompt``). The gateway writes it at the 202, before any run reads
#: the steer. A run that took the steer at a model call stores it INSIDE its own session
#: (``SessionHistoryProvider``, task 2494). The digests skip the row only then
#: (:func:`rows_for_digest`).
_ROWS_SQL = (
    "SELECT role, content, "
    "(role = 'user' AND COALESCE(custom_events @> CAST(:steer AS jsonb), false)) "
    "FROM chat_message WHERE session_id = :tid "
    "AND role IN ('user', 'assistant') ORDER BY timestamp_ms ASC, id ASC"
)
_STEER_MARK = json.dumps([{"name": "steered"}])
_STORED_SQL = (
    "SELECT session_json, transcript_digest, session_fingerprint "
    "FROM maf_agent_session WHERE organization_id = CAST(:org AS uuid) "
    "AND thread_id = :tid AND agent_name = :agent"
)
#: The save. ``WHERE EXISTS`` reads ``chat_session`` under the bound tenant,
#: so a chat that is gone, or that is not this tenant's, inserts nothing. The
#: foreign key catches a delete that lands between the check and the insert.
_UPSERT_SQL = """
    INSERT INTO maf_agent_session
        (organization_id, thread_id, agent_name, session_json,
         transcript_digest, session_fingerprint, updated_at)
    SELECT CAST(:org AS uuid), CAST(:tid AS text), CAST(:agent AS text),
           CAST(:body AS jsonb), CAST(:digest AS text), CAST(:fp AS text), now()
     WHERE EXISTS (SELECT 1 FROM chat_session WHERE id = CAST(:tid AS text)
                     AND organization_id = CAST(:org AS uuid))
    ON CONFLICT (organization_id, thread_id, agent_name) DO UPDATE SET
        session_json        = EXCLUDED.session_json,
        transcript_digest   = EXCLUDED.transcript_digest,
        session_fingerprint = EXCLUDED.session_fingerprint,
        updated_at          = now()
    RETURNING 1
"""

#: RESUME-4a-1 (``chat_run_continuity.md`` §4.12.7). The digest that a
#: continuation writes over a stored session. The column takes only 64
#: lower-case hex characters (``maf_agent_session_digest_is_sha256``,
#: migration 228), so the mark needs no migration. A real digest equals the
#: zero digest only through a SHA-256 preimage of zero. And :func:`_decide`
#: reads this value as a drop before it compares, so the next load of the
#: key gives ``digest_drop`` with the reason ``resume_stale``.
STALE_DIGEST = "0" * 64

#: The mark. ONE bound statement: an UPDATE only, so it never makes a row.
#: It has no agent predicate: ``_ROWS_SQL`` reads the rows of EVERY agent in
#: the thread, so the session of each agent in the thread is stale too.
#: The organization predicate stands beside RLS (FORCE, migration 228). A
#: row that is already stale matches nothing, so a second mark is a no-op.
_MARK_STALE_SQL = (
    "UPDATE maf_agent_session SET transcript_digest = :stale "
    "WHERE organization_id = CAST(:org AS uuid) AND thread_id = :tid "
    "AND transcript_digest <> :stale RETURNING 1"
)

Row = tuple[str, str]


class SessionHistoryProvider(InMemoryHistoryProvider):
    """MAF's in-memory history, with an append that keeps every message.

    ``InMemoryHistoryProvider.save_messages`` drops an incoming message that
    has no id when a stored message has the same role and content. A member
    who answers "yes" on two turns would lose the second answer. A run here
    sends only its own new turn, so a plain append is exact.

    It also stores each steer turn of the run (task 2494), see
    :meth:`after_run`.
    """

    def __init__(self) -> None:
        super().__init__(HISTORY_SOURCE_ID)
        #: MAF's context of the run, which holds its input. MAF gives it to
        #: :meth:`after_run` only for a run that finished, so a run that the
        #: credits stopped reads it here (:func:`keep_stopped_run`).
        self.run_context: Any = None

    async def before_run(
        self,
        *,
        agent: Any,
        session: AgentSession,
        context: Any,
        state: dict[str, Any],
    ) -> None:
        """Load the history as MAF does, and keep the context of the run."""
        self.run_context = context
        await super().before_run(agent=agent, session=session, context=context, state=state)

    async def after_run(
        self,
        *,
        agent: Any,
        session: AgentSession,
        context: Any,
        state: dict[str, Any],
    ) -> None:
        """Store the run as MAF does, with each steer turn in its place.

        A steer reaches the model as a user turn of one model request
        (``steer.SteerTurns``). MAF stores the input and the response of the
        run, and neither holds that turn. So the save asks
        ``steer.with_steer_turns`` to put each one back right after its tool
        result. The next turn then reads the member's words as their own turn.
        A run with no steer stores exactly what MAF 1.19 stores.
        """
        response = context.response
        messages = self.run_messages(context, response.messages if response else [])
        if messages:
            await self.save_messages(context.session_id, messages, state=state)

    def run_messages(self, context: Any, answer: Sequence[Message]) -> list[Message]:
        """What the session keeps of one run whose response is *answer*."""
        from orchestrator.steer import with_steer_turns

        messages: list[Message] = [*self._get_context_messages_to_store(context)]
        if self.store_inputs:
            messages.extend(context.input_messages)
        if self.store_outputs and answer:
            messages.extend(with_steer_turns(context, answer))
        return messages

    async def save_messages(
        self,
        session_id: str | None,
        messages: Sequence[Message],
        *,
        state: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Append *messages* to the session state, with no dedup."""
        if state is None or not messages:
            return
        state["messages"] = [*state.get("messages", []), *messages]


@dataclass
class StoredRow:
    """One ``maf_agent_session`` row, as the load reads it."""

    session_json: Mapping[str, Any]
    transcript_digest: str
    session_fingerprint: str


@dataclass
class LoadState:
    """What one bound load transaction read."""

    chat_exists: bool
    session_user: str = ""
    participants: list[str] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    stored: StoredRow | None = None
    #: Task 2948: the same rows less each steer row that ``stored`` holds
    #: (:func:`rows_for_digest`). ``None`` means a reader that does not know the mark,
    #: and the digests then read ``rows``.
    digest_rows: list[Row] | None = None
    #: Task 6173: ``chat_session.visibility``. Only ``private`` loads a session.
    visibility: str = "private"


@dataclass
class SessionTurn:
    """One native run's session: what the load found, and what the save needs."""

    organization_id: str
    thread_id: str
    agent_name: str
    outcome: str
    session: AgentSession
    history: SessionHistoryProvider
    fingerprint: str
    save_digest: str
    usable: bool = True

    @property
    def loaded(self) -> bool:
        """True when the stored session loaded, so the input is the current turn only."""
        return self.outcome == HIT and self.usable

    def abandon(self, reason: str) -> None:
        """Run this turn with no session: no history provider and no save."""
        self.usable = False
        _log.info(
            "native_session.abandoned",
            agent=self.agent_name, thread_id=self.thread_id[:40], reason=reason,
        )


# ── The digest and the fingerprint ──────────────────────────────────────────


def _canon(role: Any, content: Any) -> Row:
    return (str(role or ""), str(content or "").strip())


def server_rows(raw: Sequence[Sequence[Any]]) -> list[Row]:
    """The rows a digest reads: user and assistant rows that hold text.

    The same rows that the route's history loader reads. A minted agent row
    holds no text until its first checkpoint, so it drops out here.
    """
    rows = [_canon(r[0], r[1]) for r in raw]
    return [r for r in rows if r[0] in ("user", "assistant") and r[1]]


def rows_before_turn(rows: Sequence[Row], current_message: str) -> list[Row]:
    """The rows before the new user turn.

    The browser saves the new turn while the run starts, so the row may or
    may not be there. When the last row is that turn, it drops out.
    """
    out = list(rows)
    if out and out[-1] == ("user", current_message.strip()):
        out.pop()
    return out


def covered_rows(rows: Sequence[Row]) -> list[Row]:
    """The rows a stored session covers: through the last user row."""
    for index in range(len(rows) - 1, -1, -1):
        if rows[index][0] == "user":
            return list(rows[: index + 1])
    return []


def _steer_words(text: str) -> str:
    """The member's words in one steer turn, or "" when *text* is no steer note.

    ``steer.buffer_guidance`` writes ``[steer from <who>] <words>``. The newest turn
    of a run that took two or more steers ends with ``steer.steers_frame`` on its own
    line (task 3130). A steer can hold a new line, so only that frame line comes off.
    """
    from orchestrator.steer import steers_frame

    head, sep, words = text.partition("] ")
    if not sep or not head.startswith("[steer from "):
        return ""
    body, newline, last = words.rpartition("\n")
    count = re.match(r"\[(\d+) ", last)
    if newline and count and last == steers_frame(int(count.group(1))):
        words = body
    return words.strip()


def _held_steer_words(stored: StoredRow | None) -> Counter[str]:
    """The member's words of each steer turn that the stored session holds (task 2948).

    A steer turn is a user message with ``steer.STEER_TURN_KEY``. Only a model call
    that took the steer makes one (``steer.SteerTurns``). A plain user turn with the
    same words holds no steer. A session of another shape holds none.
    """
    held: Counter[str] = Counter()
    if stored is None:
        return held
    try:
        from orchestrator.steer import STEER_TURN_KEY

        bucket = (stored.session_json.get("state") or {}).get(HISTORY_SOURCE_ID) or {}
        for message in bucket.get("messages") or []:
            props = message.get("additional_properties") or {}
            if message.get("role") != "user" or props.get(STEER_TURN_KEY) is not True:
                continue
            words = _steer_words("".join(
                str(c.get("text") or "") for c in message.get("contents") or []
                if isinstance(c, Mapping) and c.get("type") == "text"
            ))
            if words:
                held[words] += 1
    except Exception:  # an odd shape holds no steer, so each steer row counts
        return Counter()
    return held


def rows_for_digest(raw: Sequence[Sequence[Any]], stored: StoredRow | None) -> list[Row]:
    """The rows that the digests read: :func:`server_rows` less each HELD steer row.

    *raw* holds ``(role, content, steered)``. ``steered`` is true for a row that the
    gateway saved as a mid-run steer, before any run read it. Such a row drops out only
    when the stored session holds that steer as a turn, one turn for each row. Any
    other steer row counts. The digest then differs, and the load gives
    ``digest_drop``, so the run reads the steer in the text history.
    """
    held = _held_steer_words(stored)
    kept: list[tuple[Any, Any]] = []
    for r in raw:
        if len(r) > 2 and r[2]:
            words = _canon(r[0], r[1])[1]
            if held[words] > 0:
                held[words] -= 1
                continue
        kept.append((r[0], r[1]))
    return server_rows(kept)


def transcript_digest(rows: Sequence[Row]) -> str:
    """SHA-256 over the role and content of each row, in order."""
    digest = hashlib.sha256()
    for role, content in rows:
        digest.update(json.dumps([role, content], ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def room_members(participants: Sequence[str], session_user: str) -> list[str]:
    """The room's member set, as ``gateway.rooms.resolve_room_access`` names it."""
    from gateway.rooms import _expand_members  # type: ignore[import-untyped, unused-ignore]

    class _Subject:
        __slots__ = ("subject",)

        def __init__(self, subject: str) -> None:
            self.subject = subject

    return list(_expand_members([_Subject(p) for p in participants], session_user))


def solo_thread(
    participants: Sequence[str], session_user: str, actor: str, visibility: str,
) -> bool:
    """True only when the acting member is the one party of the thread.

    A stored session holds the raw tool calls and tool results of earlier
    turns. The transcript shows each reader a filtered view of those turns:
    the waterline of a ``since_join`` room, and the redaction of a turn that
    a run made with access the reader does not hold (``routes/chat.py``
    ``_render_message``). A session cannot apply those filters to the model
    context. So a session loads only in a thread whose ONLY party is the
    acting member, and that member made every turn that it holds.

    Three facts must hold. The chat is private: other members read a chat of
    one with the visibility ``org`` or ``people`` (``gateway.rooms.room_is_solo``,
    task 6173). The actor made the chat (``chat_session.user_id``).
    No participant row names another subject. Any other subject fails it:
    a second member, a viewer, a ``group:`` subject or an ``org`` subject. A
    chat that another member made fails it too, even when the participant
    rows name only the actor, because an owner can remove the creator. An
    unknown actor fails it.
    """
    if (visibility or "private") != "private":
        return False
    me = str(actor or "").strip().lower()
    if not me or str(session_user or "").strip().lower() != me:
        return False
    subjects = {str(p).strip().lower() for p in participants if str(p or "").strip()}
    return subjects <= {me}


def session_fingerprint(
    *, members: Sequence[str], agent_name: str, thread_id: str, instance: str,
    actor: str = "",
) -> str:
    """SHA-256 over the actor, the member set, each member's clearance and the instance key.

    The clearance fingerprint is the one the memory cache keys on
    (``acb_memory.Clearance.fingerprint``). A room of one is not shared, and a
    room of two or more is, as ``RoomAccess.is_shared`` decides. The acting
    member is in the hash, so a session that one member saved never loads for
    another member.
    """
    from acb_memory import resolve_clearance  # type: ignore[import-untyped, unused-ignore]

    unique = sorted(set(members))
    shared = len(unique) > 1
    lines = ["v2", f"actor={str(actor or '').strip().lower()}", f"instance={instance}"]
    for member in unique:
        clearance = resolve_clearance(
            actor=member, agent_name=agent_name, thread_id=thread_id, shared=shared,
        )
        lines.append(f"member={member}|clearance={clearance.fingerprint}")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def browser_agrees(browser_history: Any, rows: Sequence[Row]) -> bool:
    """True unless the browser history dropped a user turn the session covers.

    *browser_history* is ``None`` when the caller sent no browser history (an
    API caller). Then there is nothing to compare. A regenerate drops the last
    turn and its prompt from the browser, so the browser's newest user turns
    differ from the server's.
    """
    if browser_history is None:
        return True
    server_users = [content for role, content in rows if role == "user"]
    if not server_users:
        return True
    browser_users = [
        str(m.get("content") or "").strip()
        for m in browser_history
        if isinstance(m, Mapping) and m.get("role") == "user"
        and str(m.get("content") or "").strip()
    ]
    if not browser_users:
        return False
    count = min(_BROWSER_CHECK_TURNS, len(browser_users), len(server_users))
    return browser_users[-count:] == server_users[-count:]


# ── The database (sync, in a worker thread, always bound) ───────────────────


def read_state(organization_id: str, thread_id: str, agent_name: str) -> LoadState:
    """Read the chat rows, the room and the stored session in ONE bound transaction.

    *organization_id* is required. ``tenant_session`` raises with none.
    """
    from acb_graph import tenant_session  # type: ignore[import-untyped, unused-ignore]
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        chat = s.execute(
            text(_CHAT_EXISTS_SQL), {"tid": thread_id, "org": organization_id},
        ).first()
        if chat is None:
            return LoadState(chat_exists=False)
        participants = [
            str(r[0]) for r in s.execute(text(_PARTICIPANTS_SQL), {"tid": thread_id})
        ]
        raw = list(s.execute(text(_ROWS_SQL), {"tid": thread_id, "steer": _STEER_MARK}))
        rows = server_rows([(r[0], r[1]) for r in raw])
        found = s.execute(
            text(_STORED_SQL),
            {"org": organization_id, "tid": thread_id, "agent": agent_name},
        ).first()
    stored = None
    if found is not None:
        body = found[0]
        if isinstance(body, str):
            body = json.loads(body)
        stored = StoredRow(dict(body), str(found[1]), str(found[2]))
    return LoadState(
        chat_exists=True, session_user=str(chat[0] or ""), visibility=str(chat[1]),
        participants=participants, rows=rows, stored=stored,
        digest_rows=rows_for_digest(raw, stored),
    )


def write_row(
    organization_id: str,
    thread_id: str,
    agent_name: str,
    body: str,
    digest: str,
    fingerprint: str,
) -> bool:
    """Upsert one session row. False when the chat is gone (no row written)."""
    from acb_graph import tenant_session  # type: ignore[import-untyped, unused-ignore]
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        written = s.execute(
            text(_UPSERT_SQL),
            {
                "org": organization_id, "tid": thread_id, "agent": agent_name,
                "body": body, "digest": digest, "fp": fingerprint,
            },
        ).first()
    return written is not None


def mark_row_stale(organization_id: str, thread_id: str) -> bool:
    """Write :data:`STALE_DIGEST` over each session row of the thread. True when a row changed.

    ONE bound statement under ``tenant_session``. It makes no row. A thread
    with no row, a row of another tenant and a row that is stale already change
    nothing.
    """
    from acb_graph import tenant_session  # type: ignore[import-untyped, unused-ignore]
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        marked = s.execute(
            text(_MARK_STALE_SQL),
            {"org": organization_id, "tid": thread_id, "stale": STALE_DIGEST},
        ).first()
    return marked is not None


async def mark_stale(*, organization_id: str, thread_id: str) -> str:
    """Make the next load of each session of the thread a miss (RESUME-4a-1). Never raises.

    A continuation on the note path neither loads nor saves a session
    (``resume_note``), and its reply row has no user row before it. So the
    covered rows of the next turn still end at the user row that the stored
    session holds, and that load would be a ``hit`` with no reply of the
    continuation in it. The mark drops that session, and the next turn reads
    the text history, which holds the reply.

    Returns ``marked``, ``unchanged`` (no row, or stale already) or
    ``failed``. A fault logs its type only.
    """
    loop = asyncio.get_running_loop()
    log = {"thread_id": thread_id[:40]}
    try:
        marked = await loop.run_in_executor(None, functools.partial(
            mark_row_stale, organization_id, thread_id,
        ))
    except Exception as exc:
        _log.warning("native_session.mark_stale_failed", **log, error=type(exc).__name__)
        return "failed"
    outcome = "marked" if marked else "unchanged"
    _log.info("native_session.mark_stale", **log, outcome=outcome)
    return outcome


# ── The compaction ──────────────────────────────────────────────────────────


class FramedToolResultCompactionStrategy(ToolResultCompactionStrategy):
    """MAF's ``ToolResultCompactionStrategy``, with whole frames in a cut fold
    (task 3849, ``chat_connected_systems.md`` §3.5).

    MAF folds an older tool group into one assistant message. It cuts that
    text at ``_SUMMARY_MAX_CHARS`` and ends it with ``... [truncated]``. A
    cut can drop the END line of an untrusted frame, and the next turn then
    reads an open block. This class changes only the cut text, through
    ``acb_skills.untrusted.close_cut_blocks``:

    * A split marker at the end goes: ``<<<`` with a part of a marker of a
      label of ``untrusted.FRAME_LABELS``.
    * Each open block gets its END line inside the cap.

    A fold that fits stays as MAF writes it. So does a cut fold with no open
    block and no such split marker, byte for byte. Any other ``<`` tail stays
    too: a bare ``<<<``, ``<<<EOF``, a label that no frame writes, or a git
    conflict line. A fault gives MAF's form with no text, never the raw cut.
    """

    @classmethod
    def _summary_text(cls, tool_results: list[str]) -> str:
        text = super()._summary_text(tool_results)
        try:
            label = "; ".join(tool_results) if tool_results else "no results"
            if len(f"{cls._SUMMARY_PREFIX}{label}{cls._SUMMARY_SUFFIX}") <= cls._SUMMARY_MAX_CHARS:
                return text
            from acb_skills.untrusted import close_cut_blocks

            allowed = (cls._SUMMARY_MAX_CHARS - len(cls._SUMMARY_PREFIX)
                       - len(cls._SUMMARY_TRUNCATION_MARKER) - len(cls._SUMMARY_SUFFIX))
            head = label[:max(0, allowed)].rstrip()
            whole = close_cut_blocks(head, allowed)
            if whole == head:
                return text
        except Exception as exc:  # the class only: no text of a result
            _log.warning("native_session.fold_frame_failed", error=type(exc).__name__)
            whole = ""
        return (f"{cls._SUMMARY_PREFIX}{whole}"
                f"{cls._SUMMARY_TRUNCATION_MARKER}{cls._SUMMARY_SUFFIX}")

    @classmethod
    def _cut_head(cls, text: str) -> str | None:
        """The head of a cut fold *text*, or None when *text* is no cut fold.

        A cut fold starts with ``[Tool results: ``, ends with
        ``... [truncated]]`` and holds at most ``_SUMMARY_MAX_CHARS``
        characters. The head is the text between the two."""
        start, end = cls._SUMMARY_PREFIX, f"{cls._SUMMARY_TRUNCATION_MARKER}{cls._SUMMARY_SUFFIX}"
        if (len(text) > cls._SUMMARY_MAX_CHARS or len(text) < len(start) + len(end)
                or not text.startswith(start) or not text.endswith(end)):
            return None
        return text[len(start):len(text) - len(end)]

    @classmethod
    def repair_cut_summary(cls, text: str) -> str:
        """*text*, a stored cut fold, as :meth:`_summary_text` writes it now
        (task 4423).

        A fold that the store saved before task 3849 can hold an open block
        or a split marker. The head goes through ``close_cut_blocks`` with the
        same limit as a new fold. The result is a head of the old head and
        then END lines, inside ``_SUMMARY_MAX_CHARS``. So a second repair
        changes nothing, and a fold of task 3849 stays byte for byte. A text
        that is no cut fold stays as it is. A fault gives the fold with no
        text, never the open block."""
        head = cls._cut_head(text)
        if head is None:
            return text
        try:
            from acb_skills.untrusted import close_cut_blocks

            allowed = (cls._SUMMARY_MAX_CHARS - len(cls._SUMMARY_PREFIX)
                       - len(cls._SUMMARY_TRUNCATION_MARKER) - len(cls._SUMMARY_SUFFIX))
            whole = close_cut_blocks(head, allowed)
            if whole == head:
                return text
        except Exception as exc:  # the class only: no text of a result
            _log.warning("native_session.fold_repair_failed", error=type(exc).__name__)
            whole = ""
        return (f"{cls._SUMMARY_PREFIX}{whole}"
                f"{cls._SUMMARY_TRUNCATION_MARKER}{cls._SUMMARY_SUFFIX}")


#: The message id of each fold of ``ToolResultCompactionStrategy`` (MAF 1.19,
#: ``_compaction.py``): ``tool_summary_<group id>``.
_FOLD_ID_PREFIX = "tool_summary_"


def _stored_fold(message: Any) -> Content | None:
    """The one text part of *message* when it is a cut fold of MAF, else None.

    MAF 1.19 marks its fold in four ways, and each must hold:

    * The role is ``assistant``.
    * ``message_id`` is ``tool_summary_<group id>``.
    * ``additional_properties["_group"]["_summary_of_group_ids"]`` is a list
      that holds that ONE group id.
    * The message has one part, a text, and that text is a cut fold
      (``FramedToolResultCompactionStrategy._cut_head``).

    A user turn never matches, and a tool result is never a message of its
    own. A model answer gets its id and its properties from MAF, never from
    the model's text."""
    role = getattr(message, "role", None)
    if str(getattr(role, "value", role)) != "assistant":
        return None
    message_id = getattr(message, "message_id", None)
    if not isinstance(message_id, str) or not message_id.startswith(_FOLD_ID_PREFIX):
        return None
    props = getattr(message, "additional_properties", None)
    group = props.get(GROUP_ANNOTATION_KEY) if isinstance(props, Mapping) else None
    groups = group.get(SUMMARY_OF_GROUP_IDS_KEY) if isinstance(group, Mapping) else None
    if (not isinstance(groups, list) or len(groups) != 1 or not isinstance(groups[0], str)
            or message_id != f"{_FOLD_ID_PREFIX}{groups[0]}"):
        return None
    contents = getattr(message, "contents", None)
    if not isinstance(contents, list) or len(contents) != 1:
        return None
    part = contents[0]
    text = getattr(part, "text", None)
    if getattr(part, "type", None) != "text" or not isinstance(text, str):
        return None
    if FramedToolResultCompactionStrategy._cut_head(text) is None:
        return None
    return part


def repair_stored_folds(messages: Sequence[Any]) -> int:
    """Close each open block of each cut fold in a stored history (task 4423).

    MAF folds a tool group only once. A session that the store saved before
    task 3849 can hold a fold that MAF cut through a block, and each load
    would give that open block to the model again. So the load sends each
    cut fold (:func:`_stored_fold`) through
    :meth:`FramedToolResultCompactionStrategy.repair_cut_summary`. Only the
    text of that one part changes. The message, its id and its properties
    stay. Returns the count of folds that changed. Never raises: a fault
    gives the fold with no text."""
    changed = 0
    for message in messages:
        try:
            part = _stored_fold(message)
            if part is None:
                continue
        except Exception as exc:  # an odd shape is no fold of MAF
            _log.warning("native_session.fold_repair_failed", error=type(exc).__name__)
            continue
        strategy = FramedToolResultCompactionStrategy
        try:
            repaired = strategy.repair_cut_summary(part.text)
        except Exception as exc:  # repair_cut_summary catches its own: a last guard
            _log.warning("native_session.fold_repair_failed", error=type(exc).__name__)
            repaired = (f"{strategy._SUMMARY_PREFIX}"
                        f"{strategy._SUMMARY_TRUNCATION_MARKER}{strategy._SUMMARY_SUFFIX}")
        if repaired != part.text:
            part.text = repaired
            changed += 1
    if changed:
        _log.info("native_session.folds_repaired", count=changed)
    return changed


async def compact_history(messages: Sequence[Message], token_budget: int) -> list[Message]:
    """Hold *messages* inside *token_budget* with the compaction of §15.9.6.

    ``TokenBudgetComposedStrategy`` over ``ToolResultCompactionStrategy`` and
    then ``SlidingWindowStrategy``. No ``SummarizationStrategy``: it calls a
    model, and no run pays for that call. The newest tool call group stays
    whole, so a confirm turn keeps the proposal it confirms. The tool result
    strategy is :class:`FramedToolResultCompactionStrategy`, so a cut fold
    keeps each untrusted frame whole (task 3849).
    """
    working = list(messages)
    if not working:
        return working
    strategy = TokenBudgetComposedStrategy(
        token_budget=max(1, int(token_budget)),
        tokenizer=CharacterEstimatorTokenizer(),
        strategies=[
            FramedToolResultCompactionStrategy(keep_last_tool_call_groups=1),
            SlidingWindowStrategy(keep_last_groups=_SLIDING_WINDOW_GROUPS),
        ],
    )
    await strategy(working)
    return list(included_messages(working))


def _run_off_loop(coro: Any) -> Any:
    """Run *coro* to its end on this worker thread. Never call it on a loop.

    Task 5883. MAF's compaction is async in form and CPU work in fact: it
    awaits nothing, and it folds N tool groups in about N squared time.
    Measured on 2026-12-10: 200 groups take 6 seconds, and 800 take 90. With
    a 500,000-token ceiling, a chat reaches that many before its first fold.
    On the event loop, that stops the gateway for every member.
    """
    return asyncio.run(coro)


def _history(session: AgentSession) -> list[Message]:
    bucket = session.state.get(HISTORY_SOURCE_ID)
    messages = bucket.get("messages") if isinstance(bucket, Mapping) else None
    return list(messages) if isinstance(messages, list) else []


def _restore(stored: StoredRow) -> AgentSession:
    """``AgentSession.from_dict`` through MAF's registry, then a shape check."""
    session = AgentSession.from_dict(dict(stored.session_json))
    messages = session.state.get(HISTORY_SOURCE_ID, {}).get("messages")
    if not isinstance(messages, list) or not all(isinstance(m, Message) for m in messages):
        raise ValueError("the stored session holds no message history")
    return session


# ── The load ────────────────────────────────────────────────────────────────


def _log_outcome(
    outcome: str, *, agent_name: str, thread_id: str, reason: str = "", **extra: Any,
) -> None:
    """The ONE outcome line of a load (§15.9.4)."""
    _log.info(
        "native_session.load",
        outcome=outcome, agent=agent_name, thread_id=thread_id[:40],
        reason=reason or None, **extra,
    )


def _decide(
    state: LoadState, *, covered: Sequence[Row], fingerprint: str, browser_history: Any,
    browser_covered: Sequence[Row] | None = None,
) -> tuple[str, str]:
    """(outcome, reason) of one load, before the restore."""
    stored = state.stored
    if stored is None:
        return NO_ROW, "absent"
    if stored.session_fingerprint != fingerprint:
        return FINGERPRINT_DROP, "room"
    if stored.transcript_digest == STALE_DIGEST:
        return DIGEST_DROP, "resume_stale"
    if stored.transcript_digest != transcript_digest(covered):
        return DIGEST_DROP, "transcript"
    # The browser shows each steer as a user turn, so its check reads the rows WITH them.
    if not browser_agrees(browser_history, covered if browser_covered is None else browser_covered):
        return DIGEST_DROP, "browser_dropped_turn"
    return HIT, ""


async def begin_turn(
    *,
    organization_id: str,
    thread_id: str,
    agent_name: str,
    instance: str,
    current_message: str,
    browser_history: Any,
    token_budget: int,
    actor: str = "",
) -> SessionTurn | None:
    """Load the stored session of this run. Logs ONE outcome line.

    *organization_id* and *actor* are the run binding that the executor
    resolved on the event loop. *actor* is the verified member of the run.
    Returns ``None`` when the run must use the text history with no session
    at all: the load failed, the thread has no chat row, or the thread is not
    the actor's alone (:func:`solo_thread`).
    Otherwise a :class:`SessionTurn`: on ``hit`` it holds the stored session,
    fitted to *token_budget*, and on any other outcome a fresh one.
    """
    loop = asyncio.get_running_loop()
    try:
        state = await loop.run_in_executor(
            None, functools.partial(read_state, organization_id, thread_id, agent_name),
        )
    except Exception as exc:
        _log_outcome(NO_ROW, agent_name=agent_name, thread_id=thread_id,
                     reason="load_failed", error=str(exc)[:200])
        return None
    if not state.chat_exists:
        _log_outcome(NO_ROW, agent_name=agent_name, thread_id=thread_id, reason="no_chat")
        return None
    if not solo_thread(state.participants, state.session_user, actor, state.visibility):
        # A shared room keeps the text history of main, with no load and no
        # save, so no member's model gets turns that member may not read.
        _log_outcome(NO_ROW, agent_name=agent_name, thread_id=thread_id,
                     reason="shared_room")
        return None

    # Task 2948: the digests skip each steer row that the stored session holds. The
    # browser check does not.
    prior = rows_before_turn(
        state.digest_rows if state.digest_rows is not None else state.rows, current_message)
    covered = covered_rows(prior)
    every_row = rows_before_turn(state.rows, current_message)
    browser_covered = covered_rows(every_row)
    try:
        fingerprint = session_fingerprint(
            members=room_members(state.participants, state.session_user),
            agent_name=agent_name, thread_id=thread_id, instance=instance,
            actor=actor,
        )
    except Exception as exc:
        _log_outcome(NO_ROW, agent_name=agent_name, thread_id=thread_id,
                     reason="load_failed", error=str(exc)[:200])
        return None
    outcome, reason = _decide(
        state, covered=covered, fingerprint=fingerprint, browser_history=browser_history,
        browser_covered=browser_covered,
    )
    session = AgentSession()
    extra: dict[str, Any] = {}
    if outcome == HIT and state.stored is not None:
        try:
            session = _restore(state.stored)
            history = _history(session)
            # Task 4423: a fold that a save before task 3849 cut through a block.
            repair_stored_folds(history)
            messages = await asyncio.to_thread(
                _run_off_loop, compact_history(history, token_budget))
            session.state[HISTORY_SOURCE_ID] = {"messages": messages}
        except Exception as exc:
            outcome, reason = NO_ROW, "restore_failed"
            extra["error"] = str(exc)[:200]
            session = AgentSession()
    _log_outcome(outcome, agent_name=agent_name, thread_id=thread_id, reason=reason, **extra)
    # A session that did not load starts fresh, so it holds no steer turn of an earlier
    # run. The next load then counts each steer row, so the save digest counts them too.
    saved_prior = prior if outcome == HIT else every_row
    return SessionTurn(
        organization_id=organization_id, thread_id=thread_id, agent_name=agent_name,
        outcome=outcome, session=session, history=SessionHistoryProvider(),
        fingerprint=fingerprint,
        save_digest=transcript_digest([*saved_prior, ("user", current_message.strip())]),
    )


# ── The save ────────────────────────────────────────────────────────────────


def _max_bytes() -> int:
    try:
        return int(getattr(get_settings(), "maf_session_max_bytes", DEFAULT_MAX_BYTES))
    except Exception:
        return DEFAULT_MAX_BYTES


def _body_of(turn: SessionTurn, messages: list[Message]) -> str:
    """The JSON of the session of *turn* that holds only *messages*.

    Only the message history is kept. Every other state key of the run (a
    provider's own state, for example) is left out, so nothing but the turns
    is stored.

    The dict passes through ``acb_common.pg_text.storable`` before the dump
    (incident 2026-10-09). ``session_json`` is ``jsonb``, and a tool result
    that holds a NUL dumps as ``\\u0000``, which ``jsonb`` refuses.
    """
    stored = AgentSession(session_id=turn.session.session_id)
    stored.state[HISTORY_SOURCE_ID] = {"messages": messages}
    # WS-54 fix round 2, item 5: a model answer can hold a
    # <<<SETUP:service:KEY=value>>> marker with a secret in it. The session
    # stores no value (acb_common.setup_markers).
    body = redact_tree(storable(stored.to_dict()))
    return json.dumps(body, ensure_ascii=False)


async def _session_body(
    turn: SessionTurn, token_budget: int, limit: int,
) -> tuple[str, int, int, list[int]]:
    """The compacted session as JSON, inside *limit* bytes when it can be.

    Returns ``(body, message count, bytes, the smaller budgets tried)``. The
    list is empty when the first pass fits. The body can still pass *limit*,
    and :func:`finish_turn` then refuses it.

    Task 5883. A history ceiling of 500,000 tokens can serialise above the
    byte limit. A refused save keeps the OLD row, and the next load is then a
    ``digest_drop``: the model loses each tool result. So the save compacts
    again with half the budget, at most :data:`RECOMPACT_TRIES` times, and
    never below :data:`RECOMPACT_FLOOR_TOKENS`.

    🔴 **Each try compacts the OUTPUT of the try before it.** The strategies
    mark a folded message as excluded on the message itself, and they put the
    fold only in the list that they return. A second pass over the session's
    own list would find the tool groups excluded and no fold, so it would
    drop each tool result. Fence (R7): ``test_a_recompacted_save_keeps_the_folds``.
    """
    messages = await compact_history(_history(turn.session), token_budget)
    body = _body_of(turn, messages)
    size = len(body.encode("utf-8"))
    tried: list[int] = []
    budget = token_budget
    while size > limit and budget > RECOMPACT_FLOOR_TOKENS and len(tried) < RECOMPACT_TRIES:
        budget = max(RECOMPACT_FLOOR_TOKENS, budget // 2)
        tried.append(budget)
        messages = await compact_history(messages, budget)
        body = _body_of(turn, messages)
        size = len(body.encode("utf-8"))
    return body, len(messages), size, tried


def _is_foreign_key_error(exc: BaseException) -> bool:
    from sqlalchemy.exc import IntegrityError

    return isinstance(exc, IntegrityError) and "foreign key" in str(exc).lower()


def add_closing_line(turn: SessionTurn, line: str) -> bool:
    """End the run's last answer in the session with *line* (task 3130).

    The server sends the "Not done" line after the model's answer, so MAF's
    response does not hold it. This puts it in the stored session too, as
    the stored message holds it. The last message is the answer: the line
    joins it as one more text part. A session with no answer gets a new
    answer that holds only the line. True when the line went in. Never
    raises, and a fault leaves the session as it was."""
    if not line or not turn.usable:
        return False
    try:
        state = turn.session.state.get(HISTORY_SOURCE_ID)
        messages = state.get("messages") if isinstance(state, dict) else None
        if not isinstance(messages, list):
            return False
        text = f"\n\n{line}"
        last = messages[-1] if messages else None
        role = getattr(getattr(last, "role", None), "value", getattr(last, "role", None))
        if last is not None and str(role) == "assistant" and isinstance(
                getattr(last, "contents", None), list):
            last.contents.append(Content.from_text(text))
        else:
            messages.append(Message("assistant", [text]))
        return True
    except Exception as exc:
        _log.warning("native_session.closing_line_failed", error=str(exc)[:200])
        return False


def _whole_calls(messages: Sequence[Message]) -> list[Message]:
    """*messages* with no tool call that has no result, and no result that has
    no call. A model API refuses a history that holds one of the two."""
    def ids(kind: str) -> set[str]:
        return {str(c.call_id) for m in messages for c in m.contents if c.type == kind}

    whole = ids("function_call") & ids("function_result")
    out: list[Message] = []
    for message in messages:
        message.contents = [
            c for c in message.contents
            if c.type not in ("function_call", "function_result") or str(c.call_id) in whole
        ]
        if message.contents:
            out.append(message)
    return out


def keep_stopped_run(turn: SessionTurn, updates: Sequence[Any], line: str) -> bool:
    """Put a run that its credits stopped into the session of *turn*
    (RUN-CEIL-1, task 4718).

    MAF stores a run only after it finished, so the tool results of a stopped
    run were lost, and the next turn read none of them. *updates* are the
    stream updates that the run gave. MAF builds its response from the same
    ones, so the next turn reads what it reads after a finished run. *line* is
    the server's last line of the answer. The caller then saves the session
    with :func:`finish_turn`.

    False, and no change, for a run whose own agent holds the history
    provider (WS-43h): its input is not known here."""
    context = turn.history.run_context
    if not turn.usable or context is None:
        return False
    answer = _whole_calls(AgentResponse.from_updates(list(updates)).messages)
    state = turn.session.state.setdefault(HISTORY_SOURCE_ID, {})
    state["messages"] = [
        *state.get("messages", []), *turn.history.run_messages(context, answer),
    ]
    add_closing_line(turn, line)
    return True


#: Task 7228: an answer of the NEWEST tool call of a stored chat stays whole up
#: to this many characters. The next turn may confirm the proposal in it.
NEWEST_WHOLE_CHARS = 8_000


def _uncounted(props: Mapping[str, Any] | None) -> dict[str, Any]:
    """*props* without the token count that MAF kept for the old text. MAF never
    counts a message again, so the compaction would fold a chat too early."""
    out = dict(props or {})
    group = out.get(GROUP_ANNOTATION_KEY)
    if isinstance(group, Mapping):
        out[GROUP_ANNOTATION_KEY] = {
            k: v for k, v in group.items() if k != GROUP_TOKEN_COUNT_KEY}
    return out


async def shrink_results(messages: Sequence[Message]) -> tuple[list[Message], int]:
    """*messages* with each large tool answer as its head and a handle, and the
    count of the answers that changed (task 7228).

    MAF stores the text of an answer twice (``result`` and ``items``), and each
    later turn sends it again. ``tool_result_spill.shrink_stored`` keeps the
    whole text for ``read_tool_result``. The call id stays, so each call keeps
    its answer. An answer that failed, or that holds more than text, stays.

    The messages of the run are never changed: a changed one is a copy. A fault
    on one answer leaves that answer whole."""
    from acb_skills.tool_result_spill import _plain_text, shrink_stored

    tools = {str(c.call_id): str(c.name or "") for m in messages for c in m.contents
             if c.type == "function_call"}
    newest: set[str] = set()
    for message in messages:
        newest = {str(c.call_id) for c in message.contents if c.type == "function_call"} or newest
    out: list[Message] = []
    changed = 0
    for message in messages:
        contents = list(message.contents)
        for at, part in enumerate(contents):
            if part.type != "function_result" or part.exception:
                continue
            try:
                text = _plain_text(list(part.items)) if part.items else _plain_text(part.result)
                if text is None or (
                        len(text) <= NEWEST_WHOLE_CHARS and str(part.call_id) in newest):
                    continue
                short = await shrink_stored(text, tools.get(str(part.call_id), ""))
            except Exception as exc:  # the class only: no text of a result
                _log.warning("native_session.shrink_failed", error=type(exc).__name__)
                continue
            if short is None or len(short) >= len(text):
                continue
            contents[at] = Content.from_function_result(
                part.call_id, result=short, annotations=part.annotations,
                additional_properties=dict(part.additional_properties or {}))
            changed += 1
        if any(new is not old for new, old in zip(contents, message.contents, strict=True)):
            message = copy.copy(message)
            message.contents = contents
            message.additional_properties = _uncounted(message.additional_properties)
        out.append(message)
    return out, changed


async def _shrink_turn(turn: SessionTurn) -> None:
    """Shrink the large tool answers in the session of *turn* before its save.

    Only for an org of ``CHAT_RESULT_SHRINK_ORGS``, and only for a run that
    holds ``read_tool_result``, because a handle that no tool reads is a dead
    end. It runs on the event loop of the run, because the store keys on the run
    binding. A fault leaves the session as it was."""
    from acb_skills.tool_result_spill import READ_TOOL, shrink_org_allowed
    from acb_skills.write_artifact import run_holds_tool

    try:
        if not shrink_org_allowed(turn.organization_id) or not run_holds_tool(READ_TOOL):
            return
        messages, changed = await shrink_results(_history(turn.session))
        if changed:
            turn.session.state[HISTORY_SOURCE_ID] = {
                **turn.session.state[HISTORY_SOURCE_ID], "messages": messages}
            _log.info("native_session.results_shrunk", agent=turn.agent_name,
                      thread_id=turn.thread_id[:40], count=changed)
    except Exception as exc:  # the class only
        _log.warning("native_session.shrink_failed", error=type(exc).__name__)


async def finish_turn(turn: SessionTurn, *, token_budget: int) -> str:
    """Compact, bound and save the session of a run that succeeded, or of a
    run that :func:`keep_stopped_run` kept.

    Returns ``saved``, ``too_large``, ``chat_gone``, ``failed`` or
    ``skipped``. Never raises: a save that fails leaves the run as it was.
    """
    if not turn.usable:
        return "skipped"
    log = {"agent": turn.agent_name, "thread_id": turn.thread_id[:40]}
    limit = _max_bytes()
    await _shrink_turn(turn)
    try:
        body, count, size, tried = await asyncio.to_thread(
            _run_off_loop, _session_body(turn, token_budget, limit))
    except Exception as exc:
        _log.warning("native_session.save_failed", **log, error=str(exc)[:200])
        return "failed"
    if tried:
        # Numbers only, never text.
        _log.info("native_session.recompacted_for_size", **log, bytes=size, limit=limit,
                  budget=token_budget, budgets_tried=tried, fits=size <= limit)
    if size > limit:
        _log.warning("native_session.save_refused", **log, bytes=size, limit=limit)
        return "too_large"
    loop = asyncio.get_running_loop()
    try:
        written = await loop.run_in_executor(None, functools.partial(
            write_row, turn.organization_id, turn.thread_id, turn.agent_name,
            body, turn.save_digest, turn.fingerprint,
        ))
    except Exception as exc:
        if _is_foreign_key_error(exc):
            written = False
        else:
            _log.warning("native_session.save_failed", **log, error=str(exc)[:200])
            return "failed"
    if not written:
        _log.info("native_session.chat_gone", **log)
        return "chat_gone"
    _log.info("native_session.saved", **log, bytes=size, messages=count)
    return "saved"
