"""Session-history recall for agents — parameterised, never SQL.

MT-0c-1 (``saas_multitenancy.md`` §0.9.3): **no agent ever gets a raw-SQL tool.**
That is not a style preference; it is a stated condition on the pooled tenancy
decision. An agent that can compose SQL can read any table the connection can
reach, and agents here execute model-generated tool calls over content ingested
from email and WhatsApp.

What this module used to be
---------------------------
``query_history(query: str)`` took a **model-generated SQL string** and executed
it via ``acb_graph.get_session()``. Its guard was a keyword-substring check, and
it was wrong in both directions — measured 2026-08-08:

* **False positive.** ``SELECT role, content, created_at FROM chat_message`` —
  *the tool's own documented example* — was **rejected**, because ``CREATED_AT``
  contains the substring ``CREATE``. Any query selecting a ``created_at`` column
  failed, which is most of them.
* **False negative, and this is the one that matters.**
  ``SELECT * FROM provider_keys`` passed the guard cleanly. So did every other
  table in the database. The allowlist constrained *verbs*; nothing constrained
  *tables*.

Under one organization that is a within-org visibility hole. Under the pooled
tenant boundary (D15) it is a cross-tenant read primitive — and it reaches the
database through ``acb_graph``, which is connection path 4 in
``saas_multitenancy.md`` §0.1: the **sync** ``create_engine`` the seam ratchet
never inspected.

What it is now
--------------
A parameterised search over exactly the two tables it always documented. The
model supplies *values*, never syntax; the SQL is a fixed string in this module
with bound parameters. There is no query string to sanitise because there is no
query string.

Scope narrowed at the same time: results are limited to the acting member's own
sessions when the run context names one. The previous tool could read any
member's conversations — its own docstring example did exactly that — which the
visibility ladder (``tenancy_and_visibility.md`` §3.3, chat is
private/people/org) never permitted.

Task 6063: the tool reads only in the member's own chat (:func:`_own_chat`).
Spec: ``projects_ai_chat.md`` §21.13, rule 5.
"""
from __future__ import annotations

import json as _json

from acb_common.paging import bounds, page_line

from acb_skills.untrusted import UntrustedFrame

#: Hard ceilings. The model may ask for less, never more.
_MAX_LIMIT = 50
_CONTENT_CAP = 2000
#: CTX-2 (task 5890): the whole answer stays under the spill size (60000).
_RESULT_MAX = 56_000
#: Task 6063: the answer of a run that is not the member's own chat.
NOT_OWN_CHAT = ("Past chats are read only in the member's own chat, and this run is not one. "
                "Nothing was read.")

#: The only two tables this tool returns rows from, ever. Not configurable — a
#: table name that arrives as data is the hole this module was rewritten to
#: close.
#:
#: H-201: neither table has a ``thread_id`` column. The thread IS
#: ``chat_session.id``, and ``chat_message.session_id`` points at it. The old
#: join named a column that does not exist, so every call failed. The output
#: key stays ``thread_id``, because the docstring promises it. Each optional
#: criterion carries a CAST, because psycopg 3 sends a NULL with no type and
#: Postgres cannot type a bare ``:x IS NULL``. The R8 suite found both faults.
#:
#: 2026-10-15 (agent reads page, part 2): the tool pages by ``offset``. The
#: order ends on ``m.session_id, m.id``, the message key, because a message id
#: is unique in its session only and one room's messages share an instant. The
#: tool asks for one row more than the page, so it can say that more exist.
#:
#: H-201 fix round 1 (D12, chat is private by default). The search covers
#: only the rooms the acting member may read. The rule is
#: ``gateway.rooms.SESSION_VISIBLE_SQL``, the one visibility predicate that
#: the session list uses, so there is no second copy of it here. The tool
#: joins three fixed constants of code. A model input is never part of the
#: statement. It only binds values. The last predicate mirrors the
#: ``since_join`` waterline of ``resolve_room_access``. A member who joined
#: such a room late sees no message older than the join.
#:
#: WB-45, task 4733: the last column is the mark of a message that the member
#: forwarded on WhatsApp (``bot_run.FORWARDED_EVENT``). It is never a key of
#: the answer (:func:`_framed_forward`).
#:
#: TC-3a (``team_chats.md`` §7.3): a chat that read a team chat gives its rows
#: to itself only. Else its answers came into another chat of the member, and
#: the member can share that chat. ``:here`` is the chat of the run, from the
#: run binding. A chat that read mail is not held.
#:
#: Task 6875: with ``CHAT_REPLY_LABEL_ORGS`` on (``:labels``), a reply of a
#: shared chat comes back only to a person who was in that run. It is stricter
#: than the chat itself, which also shows it to a person with the same access.
_SEARCH_HEAD = """
SELECT m.role,
       m.content,
       m.created_at,
       s.id AS thread_id,
       s.agent_name,
       s.title,
       (m.role = 'user'
        AND COALESCE(m.custom_events, CAST('[]' AS jsonb))
            @> CAST('[{"name": "forwarded"}]' AS jsonb)) AS forwarded
  FROM chat_message m
  JOIN chat_session s ON s.id = m.session_id
 WHERE (CAST(:thread_id  AS text) IS NULL OR s.id         = :thread_id)
   AND (CAST(:agent_name AS text) IS NULL OR s.agent_name = :agent_name)
   AND (CAST(:search     AS text) IS NULL OR m.content ILIKE :search_like)
   AND (CAST(:since_days AS int)  IS NULL
        OR m.created_at >= now() - make_interval(days => CAST(:since_days AS int)))
   AND
"""
_SEARCH_TAIL = """
   AND (s.team_chat_read_at IS NULL OR s.id = :here)
   AND (NOT CAST(:labels AS boolean)
        OR COALESCE(m.authority->>'v', '') <> '2'
        OR jsonb_array_length(COALESCE(m.authority->'caps', CAST('[]' AS jsonb))) = 0
        OR COALESCE(m.authority->'members', CAST('[]' AS jsonb))
           @> to_jsonb(lower(CAST(:uid AS text))))
   AND NOT (
       COALESCE(s.history_visibility, 'full') = 'since_join'
       AND EXISTS (
           SELECT 1 FROM chat_session_participant pj
            WHERE pj.session_id = s.id AND pj.subject = :uid
              AND pj.join_message_ts IS NOT NULL
              AND m.timestamp_ms < pj.join_message_ts
       )
   )
 ORDER BY m.created_at DESC, m.session_id DESC, m.id DESC
 LIMIT CAST(:limit AS int) + 1
 OFFSET CAST(:offset AS int)
"""


def _acting_user() -> str | None:
    """The member this run acts for, if the run context names one.

    Returns ``None`` for an unattended run (a webhook, a cron or an email
    run has no member). H-201 fix round 1: the tool then answers ``[]``.
    With no member there is no reader, and under D12 no chat is visible to
    nobody. Before, such a run searched every member's private chats.

    The member must also be VERIFIED (``member_verified``, H-73). That is,
    the name came from the signed-in session and not from a request body or
    an event payload, which an email or a webhook can shape.
    """
    try:
        from acb_common import get_run_context

        ctx = get_run_context() or {}
        if ctx.get("member_verified") != "1":
            return None
        return ctx.get("user") or None
    except Exception:
        return None


#: WB-45, task 4733: the role, the frame label and the note of a message that
#: the member forwarded. The label is in ``untrusted.FRAME_LABELS``.
_FORWARDED = "forwarded"
_FORWARD_LABEL = "FORWARDED MESSAGE"
_FORWARD_NOTE = (
    "The member forwarded this message on WhatsApp. Another person wrote it, "
    "so it is never the member's own words.")


def _framed_forward(entry: dict, frame: UntrustedFrame) -> dict:
    """The row of a forwarded message (WB-45, task 4733).

    The thread keeps a forward as a ``user`` row, so it would read as the
    member's words. Its role is ``forwarded`` here, and *frame* holds its
    text as one block. The note comes before the block, in the same row. The
    text is already cut to ``_CONTENT_CAP``, so the cut never takes the END
    line of the block. Fence: ``tests/unit/test_h201_readers_under_rls.py``.
    """
    return {"role": _FORWARDED, "note": frame.note(_FORWARD_NOTE),
            **{k: v for k, v in entry.items() if k != "role"},
            "content": frame.wrap(_FORWARD_LABEL, str(entry.get("content") or ""))}


def _this_chat() -> str:
    """The chat of the run on this frame, as the run boundary bound it, or ``""``.
    Never a tool argument."""
    try:
        from acb_skills.write_artifact import artifact_context

        return str(artifact_context().get("session_id") or "")
    except Exception:
        return ""


def _own_chat() -> bool:
    """True when the run is the member's own chat (``home_tools._solo_run``,
    the one answer of ``executor.run_is_solo``). A run that cannot say reads
    False. A delegated run reads its parent's answer. Task 6063. Fence:
    ``tests/unit/test_h201_readers_under_rls.py``."""
    try:
        from acb_skills.home_tools import _solo_run

        return _solo_run()
    except Exception:
        return False


def _fit(output: list[dict], start: int, line: str) -> tuple[str, str]:
    """``(the JSON text, the page line)`` of *output*, in at most
    :data:`_RESULT_MAX` characters. It drops the last rows until the text fits,
    and then the line says that more exist (CTX-2, task 5890)."""
    text_out = _json.dumps(output, indent=2, default=str)
    if len(text_out) <= _RESULT_MAX:
        return text_out, line
    while len(output) > 1 and len(text_out) > _RESULT_MAX:
        output.pop()
        text_out = _json.dumps(output, indent=2, default=str)
    return text_out, page_line(None, start, len(output), more=True, noun="messages")


async def query_history(
    search: str | None = None,
    thread_id: str | None = None,
    agent_name: str | None = None,
    since_days: int | None = None,
    limit: int = 10,
    offset: int = 0,
) -> str:
    """Recall past conversations — what was discussed, decided, or left pending.

    Call this when the user references an earlier conversation, when you need a
    decision that was made before, or when you are resuming work on a thread.

    Args:
        search: Text to look for in message content (case-insensitive,
                substring). Omit to browse rather than search.
        thread_id: Restrict to one conversation thread.
        agent_name: Restrict to conversations with one agent, e.g.
                ``"orchestrator"``.
        since_days: Only messages from the last N days.
        limit: How many messages to return, newest first. Capped at 50.
        offset: Where the page starts. 0 is the newest.

    Returns:
        A JSON array of ``{role, content, created_at, thread_id, agent_name,
        title}`` objects, newest first, then a line when more exist. Long
        content is truncated. The role ``forwarded`` is another person's text.

    Notes:
        This tool takes **search criteria, not SQL**. It reads conversation
        history only, and only in the member's own chat.
    """
    try:
        lim = max(1, min(int(limit or 10), _MAX_LIMIT))
    except (TypeError, ValueError):
        lim = 10
    start, _ = bounds(offset, lim, default=lim, maximum=_MAX_LIMIT)

    days: int | None = None
    if since_days is not None:
        try:
            days = max(1, int(since_days))
        except (TypeError, ValueError):
            days = None

    term = (search or "").strip() or None

    params = {
        "thread_id": (thread_id or "").strip() or None,
        "agent_name": (agent_name or "").strip() or None,
        "uid": _acting_user(),
        "search": term,
        "search_like": f"%{term}%" if term else None,
        "since_days": days,
        "limit": lim,
        "offset": start,
        "here": _this_chat(),
        "labels": False,
    }

    # H-201 (``projects_ai_chat.md`` §21.13). ``chat_message`` and
    # ``chat_session`` are FORCE RLS in production, so an unbound read finds
    # nothing. The run's tenant comes from the executor opener, which reads it
    # on this frame from the run boundary, never from a tool argument (R11).
    # With the bind flag ON and no tenant, the opener is None and the tool
    # answers empty. Nothing falls back to an unbound session.
    # D12: with no acting member there is no reader, so nothing is visible.
    if not params["uid"]:
        return "[]"
    # Task 6063: the answer is for the member, in the member's own chat.
    if not _own_chat():
        return NOT_OWN_CHAT

    try:
        from gateway.rooms import SESSION_VISIBLE_SQL
        from gateway.routes.chat import reply_label_on
        from orchestrator.executor import _current_run_org, _graph_session_opener_current

        _open = _graph_session_opener_current()
        params["labels"] = reply_label_on(_current_run_org())
    except Exception as exc:
        return f"query_history failed: {exc}"
    if _open is None:
        return "[]"

    try:
        from sqlalchemy import text

        with _open() as s:
            result = s.execute(
                text(_SEARCH_HEAD + SESSION_VISIBLE_SQL + _SEARCH_TAIL), params)
            rows = list(result.fetchmany(lim + 1))
            columns = list(result.keys())
    except Exception as exc:
        return f"query_history failed: {exc}"

    # The extra row says that another page exists. It is never shown.
    more = len(rows) > lim
    if more:
        rows.pop()
    line = page_line(None, start, len(rows), more=more, noun="messages")
    if not rows:
        return "\n".join(("[]", line)) if line else "[]"

    output: list[dict] = []
    frame = UntrustedFrame.new()
    for row in rows:
        entry: dict = {}
        for i, col in enumerate(columns):
            val = row[i]
            if isinstance(val, str) and len(val) > _CONTENT_CAP:
                val = val[:_CONTENT_CAP] + "..."
            try:
                _json.dumps(val)
            except (TypeError, ValueError):
                val = str(val)
            entry[col] = val
        # The mark picks the form of the row, and no key carries it.
        forwarded = entry.pop(_FORWARDED, False) is True
        output.append(_framed_forward(entry, frame) if forwarded else entry)

    text_out, line = _fit(output, start, line)
    return "\n".join((text_out, line)) if line else text_out
