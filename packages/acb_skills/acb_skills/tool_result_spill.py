"""A large tool result as a preview and a handle (CTX-1, Metorite #825).

Spec: ``project-docs/specs/one_assistant_context.md`` §7.1.

A model call sends each earlier tool result again, and the stored session
sends it in every later turn. A mail thread, a CRM list or an MCP page with no
cap can be 100K characters. Behind ``TOOL_RESULT_SPILL`` (``off``, ``shadow``
or ``on``, default ``off``), one per-run :class:`SpillToolResults` middleware
keeps a result above ``TOOL_RESULT_SPILL_CHARS`` in this process and gives the
model a preview, a handle (``tr_<8 hex>``) and one footer line. The tool
:func:`read_tool_result` reads the rest in pages.

Rules that bind:

1. **No lasting copy.** The store is an in-process LRU with a TTL, as the
   dropped-list cache of ``narrowing`` is. It writes no ``agent_blob`` row and
   no artifact, because a lasting copy of mail breaks the rule of
   ``test_mail_copies_in_chat_stores.py``.
2. **Tenancy (R5).** The key is the run's org, member and thread plus the ref.
   All three come from the run binding. No tool argument names them, and a
   run with a missing part keeps nothing. Another key finds "not found".
3. **Untrusted text stays framed.** An entry is untrusted when its text holds
   a marker shape, when its tool is an MCP tool, when its pack owner reads
   stranger text, or when the session is marked. A failed check counts as
   marked. The preview closes an open frame with that frame's own END line.
   A read of an untrusted entry marks the session first, then frames each page
   in a NEW :class:`UntrustedFrame`.
4. **The number check sees the full text.** The provider goes first in the
   provider list, so this middleware is outermost. ``RecordToolResults`` reads
   the full result inside it, and only then does the spill replace it.
5. **Exempt:** ``narrow_and_read`` (it bounds its own output), the delegation
   tools, the tools that wait for the member, and the read tool itself. The
   executor keeps a long sub-agent answer itself, under the PARENT's key
   (:func:`spill_result` with *owner*, CAPS-2).
6. **Bounded (CAPS-2).** Each owner has an entry cap and a character cap, and
   the process has an entry cap and a byte cap. The store keeps a running
   byte count, so a check never sums the entries again. A full store evicts
   the owner's own oldest entry first, then the oldest entry of the heaviest
   owner. Each eviction pass logs ONE ``tool_result.evicted`` line. A read of
   an evicted ref answers :data:`NOT_FOUND`.
7. **The cut (task 6399).** For an org of ``SMALL_MESSAGES_CUT_ORGS``, the same
   middleware cuts the result of an outside MCP tool (:func:`_cut_source`:
   MAF's MCP client made its callable) that did not spill and is longer
   than ``SMALL_MESSAGES_RESULT_CHARS`` (:func:`trim`). The model reads the
   head, one note line and, when it is safe, the last line. No ref exists.
   Rules 3, 4 and 5 hold for the cut too. A first-party tool and an MCP
   loader are never cut: CTX-2 (task 5890) and task 5428 bound each
   first-party answer by owner decision, so a cut of it can only lose the
   next step. ``api_read`` and ``data_fetch`` carry the MCP key, and they
   are first-party. ``compute_run`` keeps the full text (:data:`TRIMMED_KEY`).

The logs hold the tool name, counts and flags. They hold no result text.
"""
from __future__ import annotations

import contextlib
import contextvars
import re
import secrets
import sys
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded
from agent_framework import ContextProvider, FunctionMiddleware

from acb_skills.egress import (
    MCP_LOADER_KEY,
    UNTRUSTED_INPUT_AGENTS,
    _from_mcp,
    is_delegation_tool,
    mark_untrusted_answer,
    session_is_marked,
)
from acb_skills.tool_guard import tool_name
from acb_skills.untrusted import (
    FRAME_LABELS,
    MARKER_LINE_RE,
    UntrustedFrame,
    has_marker_shape,
)

_log = get_logger("acb_skills.tool_result_spill")

SOURCE_ID = "metorite-tool-result-spill"
COMPUTE_SOURCE_ID = "metorite-keep-for-compute"

#: A stored result lives this long in the gateway process (CAPS-2: 4 hours).
TTL_S = 4 * 60 * 60

#: The most results the process keeps. When this cap binds, the owner with the
#: most ENTRIES loses its oldest one first. When the byte cap binds, the owner
#: with the most BYTES does (:func:`_pressure_oldest`). So a small owner keeps
#: its refs. It is 32 owners at the per-owner cap.
MAX_ENTRIES = 8_192

#: SBX-19: the most entries and characters ONE owner (org, member, thread)
#: keeps. ``KeepForCompute`` keeps every plain-text result of a run, so a busy
#: chat must not push another org's refs out. 256 entries is about 32 turns of
#: 8 tool calls. 20 M characters is ten of the largest result (2 M). The
#: oldest entry of the SAME owner goes first.
MAX_OWNER_ENTRIES = 256
MAX_OWNER_CHARS = 20_000_000

#: The most characters of one result that the store keeps. It is the input
#: bound of ``compute_run`` (``MAX_INPUT_BYTES``, 2 MiB).
MAX_STORED_CHARS = 2_000_000

#: The most bytes the store keeps in all, across every entry, each entry
#: measured by ``sys.getsizeof`` of its text. An add that would pass it evicts
#: the oldest entry of the heaviest owner first. An entry larger than this is
#: not stored, and the result passes through whole.
MAX_TOTAL_BYTES = 256 * 1024 * 1024

#: The size of one page of :func:`read_tool_result`.
PAGE_CHARS = 48_000

#: The preview keeps at least this many characters of the head exactly as the
#: tool returned them, because the stream cuts a tool result there
#: (``event_translator``, 2000 characters).
PREVIEW_FLOOR = 2000

#: Tools that never spill (rule 5). The others are the delegation tools,
#: which :func:`is_delegation_tool` names.
READ_TOOL = "read_tool_result"
EXEMPT_TOOLS: frozenset[str] = frozenset({
    "narrow_and_read", READ_TOOL,
    # They wait for the member, and their result is the member's answer.
    "ask_questions", "request_confirmation",
})

_REF = re.compile(r"^tr_[0-9a-f]{8}$")

NOT_FOUND = (
    "That stored result was not found. It is gone, or it never existed in this "
    "chat. A stored result lives for 4 hours in this chat only. Call the "
    "tool again."
)
BAD_OFFSET = "read_tool_result: offset must be 0 or more."

FRAME_LABEL = "TOOL RESULT"


@dataclass(frozen=True)
class _Entry:
    expiry: float
    text: str
    untrusted: bool
    tool: str
    total: int
    #: The bytes of :attr:`text` (``sys.getsizeof``). The store counts it.
    size: int = field(init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", sys.getsizeof(self.text))


_MISSING: Any = object()


class _Store(OrderedDict):  # type: ignore[type-arg]
    """The store, with :attr:`bytes`, the running sum of the entry sizes.

    Each add, replace, pop and clear moves the sum (CAPS-2), so a check of
    :data:`MAX_TOTAL_BYTES` never walks the entries.
    """

    def __init__(self) -> None:
        super().__init__()
        self.bytes = 0

    def __setitem__(self, key: Any, value: _Entry) -> None:
        old = super().get(key)
        super().__setitem__(key, value)
        self.bytes += value.size - (old.size if old is not None else 0)

    def pop(self, key: Any, default: Any = _MISSING) -> Any:
        entry = super().pop(key, _MISSING)
        if entry is _MISSING:
            if default is _MISSING:
                raise KeyError(key)
            return default
        self.bytes -= entry.size
        return entry

    def __delitem__(self, key: Any) -> None:
        self.pop(key)

    def popitem(self, last: bool = True) -> tuple[Any, _Entry]:
        key, entry = super().popitem(last)
        self.bytes -= entry.size
        return key, entry

    def clear(self) -> None:
        super().clear()
        self.bytes = 0


#: (org, member, thread, ref) -> the entry.
_STORE: _Store = _Store()


def owner_key() -> tuple[str, str, str] | None:
    """The public name of :func:`_owner_key`. The executor reads the PARENT's
    key with it before a sub-agent runs (CAPS-2)."""
    return _owner_key()


def _owner_key() -> tuple[str, str, str] | None:
    """The run's org, member and thread, from the run binding only (R5).

    It reads what ``narrowing._owner_key`` reads. ``None`` when any part is
    missing, so nothing is kept or found.
    """
    try:
        from acb_common.db import current_tenant
        from acb_llm.routed import run_attribution

        from acb_skills.write_artifact import artifact_context

        org = str(current_tenant() or "").strip()
        member = str(run_attribution().get("member") or "").strip()
        ctx = artifact_context() or {}
        thread = str(ctx.get("session_id") or "").strip()
        if not thread:
            from acb_common import get_run_context

            thread = str((get_run_context() or {}).get("thread_id") or "").strip()
    except Exception:
        return None
    if not (org and member and thread):
        return None
    return org, member, thread


class _Evicted:
    """The count and the bytes of the entries that ONE pass evicts, by reason.

    :meth:`log` writes one ``tool_result.evicted`` line with counts only. It
    holds no text, no ref and no owner.
    """

    REASONS = ("ttl", "owner_cap", "process_entries", "process_bytes")

    def __init__(self) -> None:
        self.count: dict[str, int] = {}
        self.bytes = 0

    def add(self, reason: str, entry: _Entry) -> None:
        self.count[reason] = self.count.get(reason, 0) + 1
        self.bytes += entry.size

    def log(self) -> None:
        if not self.count:
            return
        reasons = [r for r in self.REASONS if r in self.count]
        event = _log.info if reasons == ["ttl"] else _log.warning
        event("tool_result.evicted", reason="+".join(reasons),
              count=sum(self.count.values()), bytes=self.bytes,
              entries_left=len(_STORE), bytes_left=_STORE.bytes)


def _sweep(now: float) -> None:
    gone = _Evicted()
    for key in [k for k, e in _STORE.items() if e.expiry <= now]:
        entry = _STORE.pop(key, None)
        if entry is not None:
            gone.add("ttl", entry)
    gone.log()


def clear_store() -> None:
    """Drop every stored result. For a test."""
    _STORE.clear()


def _stored_bytes(text: str) -> int:
    """The bytes that the store would count for *text*: its stored part."""
    stored = text if len(text) <= MAX_STORED_CHARS else text[0:MAX_STORED_CHARS]
    return sys.getsizeof(stored)


def _keep(owner: tuple[str, str, str], text: str, untrusted: bool, tool: str) -> str | None:
    """Keep *text* and return its ref, or ``None`` when it cannot fit the
    byte cap (:data:`MAX_TOTAL_BYTES`). The owner's own oldest entries go
    first, then the oldest entries of the heaviest owner, until the new entry
    fits. One ``tool_result.evicted`` line names what went."""
    stored = text[0:MAX_STORED_CHARS]
    chars = len(stored)
    size = sys.getsizeof(stored)
    if size > MAX_TOTAL_BYTES or chars > MAX_OWNER_CHARS:
        return None
    now = time.monotonic()
    _sweep(now)
    gone = _Evicted()
    # The owner's own cap first: the oldest entry of the SAME owner goes.
    mine = [k for k in _STORE if k[:3] == owner]
    held = sum(len(_STORE[k].text) for k in mine)
    while mine and (len(mine) >= MAX_OWNER_ENTRIES or held + chars > MAX_OWNER_CHARS):
        entry = _STORE.pop(mine.pop(0))
        held -= len(entry.text)
        gone.add("owner_cap", entry)
    # The process cap: the owner that causes the pressure loses its oldest
    # entry, so one busy owner cannot evict the refs of another. The entry
    # cap takes from the owner with the MOST ENTRIES, and the byte cap from
    # the owner with the MOST BYTES.
    while _STORE and (_STORE.bytes + size > MAX_TOTAL_BYTES or len(_STORE) >= MAX_ENTRIES):
        by_entries = len(_STORE) >= MAX_ENTRIES
        entry = _STORE.pop(_pressure_oldest(by_entries=by_entries))
        gone.add("process_entries" if by_entries else "process_bytes", entry)
    gone.log()
    ref = "tr_" + secrets.token_hex(4)
    _STORE[(*owner, ref)] = _Entry(now + TTL_S, stored, untrusted, tool, len(text))
    return ref


def _pressure_oldest(*, by_entries: bool) -> tuple[str, str, str, str]:
    """The oldest key of the owner that holds the most entries
    (*by_entries*) or else the most bytes."""
    load: dict[tuple[str, str, str], int] = {}
    for k, e in _STORE.items():
        load[k[:3]] = load.get(k[:3], 0) + (1 if by_entries else e.size)
    heavy = max(load, key=lambda o: load[o])
    return next(k for k in _STORE if k[:3] == heavy)


def peek_entry(ref: str) -> _Entry | None:
    """The stored entry of *ref* for the run's own key, or ``None``.

    A foreign org, member or thread, a missing run binding, a malformed ref
    and an expired ref all answer ``None``, so the caller gives ONE text for
    every case. It marks no session, and it frames nothing.
    """
    owner = _owner_key()
    key = str(ref or "").strip()
    if owner is None or not _REF.match(key):
        return None
    _sweep(time.monotonic())
    entry = _STORE.get((*owner, key))
    if entry is not None:
        _STORE.move_to_end((*owner, key))
    return entry


def peek(ref: str) -> tuple[str, bool] | None:
    """``(text, untrusted)`` of a stored result of THIS run's owner, or ``None``.

    SBX-19: ``compute_run`` reads its inputs here. Unlike
    :func:`read_tool_result`, it does NOT mark the session. The caller holds
    the chat itself (``mark_untrusted_answer``) when an input is untrusted.
    """
    entry = peek_entry(ref)
    return None if entry is None else (entry.text, entry.untrusted)


# ── The text of a result ─────────────────────────────────────────────────────

def _plain_text(result: Any) -> str | None:
    """The text of a result that is ALL text, or ``None``.

    A string, or a list of text contents. Anything else (an image, a card, an
    approval request) stays as it is.
    """
    if isinstance(result, str):
        return result
    if isinstance(result, (list, tuple)) and result:
        parts: list[str] = []
        for item in result:
            if isinstance(item, str):
                parts.append(item)
            elif getattr(item, "type", "") == "text" and isinstance(
                    getattr(item, "text", None), str):
                parts.append(item.text)
            else:
                return None
        return "\n".join(parts)
    return None


def _is_delegation(function: Any) -> bool:
    """A delegation tool, by its name or by the ``__delegates_to__`` mark of
    the callable that a ``FunctionTool`` wraps."""
    inner = getattr(function, "func", None)
    return is_delegation_tool(function) or (inner is not None and is_delegation_tool(inner))


def _source(function: Any) -> str:
    if _from_mcp(function):
        return "mcp"
    if _pack_owner(function):
        return "pack"
    return "core"


def _pack_owner(function: Any) -> str:
    for item in (function, getattr(function, "func", None)):
        owner = getattr(item, "__cc_pack_owner__", None)
        if owner:
            return str(owner)
    return ""


def _sync_untrusted(function: Any, text: str) -> bool:
    return (
        has_marker_shape(text)
        or _from_mcp(function)
        or _pack_owner(function) in UNTRUSTED_INPUT_AGENTS
    )


async def _untrusted(function: Any, text: str) -> bool:
    """True when the entry counts as stranger text. A failed check is True."""
    if _sync_untrusted(function, text):
        return True
    try:
        return await session_is_marked()
    except Exception:
        return True


# ── The preview ──────────────────────────────────────────────────────────────

def _open_frames(text: str) -> list[tuple[str, str]]:
    """The frames that *text* opens and does not close, outermost first."""
    stack: list[tuple[str, str]] = []
    for line in text.splitlines():
        match = MARKER_LINE_RE.match(line.strip())
        if not match:
            continue
        ends, label, token = match.groups()
        if ends:
            if (label, token) in stack:
                while stack and stack.pop() != (label, token):
                    pass
        else:
            stack.append((label, token))
    return stack


def _cut_point(text: str, limit: int) -> int:
    """The end of the preview: *limit*, moved back to a line end if one lies
    between the floor and the limit."""
    if len(text) <= limit:
        return len(text)
    floor = min(PREVIEW_FLOOR, limit)
    at = text.rfind("\n", floor, limit)
    return at + 1 if at != -1 else limit


def _footer(ref: str, text_len: int, text: str, shown: int, stored: int) -> str:
    tokens = round(text_len / 4, -2)
    lines = text.count("\n") + 1
    note = ""
    if stored < text_len:
        note = f" Only the first {stored:,} chars are stored."
    return (
        f"[Stored result {ref}: {text_len:,} chars, ~{int(tokens):,} tokens, "
        f"{lines:,} lines. Shown: chars 0-{shown:,}.{note} Call "
        f'{READ_TOOL}(ref="{ref}", offset={shown}) to read on.]'
    )


#: A number of :func:`_footer`, with a comma in each group of three digits.
#: ASCII digits only, and at most 15 of them.
_FOOTER_NUMBER = r"[0-9]{1,3}(?:,[0-9]{3}){0,4}"


def is_spill_footer(line: str, ref: str) -> bool:
    """True when *line* is exactly the footer that :func:`_footer` writes for
    *ref* (task 3849).

    The ref stands in both places, and each number field holds at most 15
    ASCII digits. A word in place of a number, another ref or more text
    gives False. The shape alone proves nothing, because a server can write
    it too. So a caller asks only for the ref that the spill of its own
    call wrote (:func:`recording_spill`)."""
    key = str(ref or "")
    if not _REF.match(key):
        return False
    r = re.escape(key)
    n = _FOOTER_NUMBER
    pattern = (
        rf"\[Stored result {r}: {n} chars, ~{n} tokens, {n} lines\. "
        rf"Shown: chars 0-{n}\.(?: Only the first {n} chars are stored\.)? "
        rf'Call {READ_TOOL}\(ref="{r}", offset=[0-9]{{1,15}}\) to read on\.\]'
    )
    return re.fullmatch(pattern, str(line or "")) is not None


#: Task 3849: the ``(ref, hint)`` pair of each preview that the spill wrote in
#: ONE call. *hint* is the line before the footer, or "" (DATA-2f). The MCP
#: gate sets a new list for each call (:func:`recording_spill`). A list, so a
#: copy of the context still writes the same one. Outside such a call it is
#: None.
_SPILLED_REFS: contextvars.ContextVar[list[tuple[str, str]] | None] = contextvars.ContextVar(
    "_tool_result_spilled_refs", default=None)


@contextlib.contextmanager
def recording_spill() -> Iterator[list[tuple[str, str]]]:
    """A new list of the ``(ref, hint)`` pairs that :class:`SpillToolResults`
    writes inside this block (task 3849). ``_maf_mcp._call_and_frame`` opens
    it around ONE call, so the frame lifts out only the footer of that call's
    own ref, and the hint line that the spill wrote for it."""
    refs: list[tuple[str, str]] = []
    token = _SPILLED_REFS.set(refs)
    try:
        yield refs
    finally:
        _SPILLED_REFS.reset(token)


def _record_spill(ref: str, hint: str = "") -> None:
    refs = _SPILLED_REFS.get()
    if refs is not None:
        refs.append((ref, hint if is_spill_hint(hint) else ""))


#: The most characters of a hint line (DATA-2f). A hint is a fixed sentence.
SPILL_HINT_MAX = 300

#: DATA-2f: the sentence that names ``data_fetch``. ``api_tools`` imports it,
#: so acb_skills never imports the orchestrator.
DATA_FETCH_HINT = ("For the whole list, call data_fetch. It stores every row, and data_query "
                   "and make_document answer from it.")

#: DATA-2f: the closed list of hint lines. A spill hint is a fixed Metorite
#: text from ``SPILL_HINTS``. The frame lifts a hint out of the untrusted
#: block, so a hook that gives any other text, also one that echoes the words
#: of an API, gets no line, no record and no lift.
SPILL_HINTS: frozenset[str] = frozenset({DATA_FETCH_HINT})


def is_spill_hint(hint: str) -> bool:
    """True when *hint* can stand as its own line before the footer
    (DATA-2f). A spill hint is a fixed Metorite text from
    :data:`SPILL_HINTS`. Each member is also a str of 1 to
    :data:`SPILL_HINT_MAX` characters, with no line break, no space at either
    end and no marker shape. The frame lifts a hint out of the block, so a
    hint of another text is never written, recorded or lifted."""
    return (isinstance(hint, str) and hint in SPILL_HINTS
            and 0 < len(hint) <= SPILL_HINT_MAX
            and hint == hint.strip() and len(hint.splitlines()) == 1
            and "<<<" not in hint and ">>>" not in hint)


def _spill_hint(function: Any, text: str) -> str:
    """The extra line that a tool asks for before the footer of its preview.
    A tool sets ``__spill_hint__`` on its function: it takes the text and
    gives the line, or "". A fault, or a line that fails
    :func:`is_spill_hint`, gives "" (DATA-2f)."""
    for item in (function, getattr(function, "func", None)):
        hook = getattr(item, "__spill_hint__", None)
        if callable(hook):
            try:
                hint = hook(text)
            except Exception:
                return ""
            return hint if is_spill_hint(hint) else ""
    return ""


def _framed_head(text: str, limit: int) -> tuple[str, int]:
    """The head of *text* up to *limit* (:func:`_cut_point`), an END line for
    each frame that the head opens and does not close, and a last line end.
    Also the end of the head in *text*. The head is the text exactly as it
    was. A marker of a label that is not in ``FRAME_LABELS`` opens no frame
    (task 3849). ``untrusted._label`` refuses such a label for every frame.
    :func:`preview` and :func:`trim` both start with it (rule 3)."""
    end = _cut_point(text, limit)
    head = text[0:end]
    closers = [
        UntrustedFrame(token).close_line(label)
        for label, token in reversed(_open_frames(head)) if label in FRAME_LABELS
    ]
    parts = [head if head.endswith("\n") or not closers else head + "\n"]
    parts.extend(line + "\n" for line in closers)
    body = "".join(parts)
    if not body.endswith("\n"):
        body += "\n"
    return body, end


def preview(text: str, ref: str, limit: int, hint: str = "") -> str:
    """The preview of *text*: its head, an END line for each open frame, and
    the footer (:func:`_framed_head`)."""
    body, end = _framed_head(text, limit)
    stored = min(len(text), MAX_STORED_CHARS)
    if is_spill_hint(hint):  # its own line: the footer stays exact (``is_spill_footer``)
        body += hint + "\n"
    return body + _footer(ref, len(text), text, end, stored)


# ── Task 6399: cut a long result, with no handle ─────────────────────────────

#: The one note line after a cut result (task 6399, ``SMALL_MESSAGES_CUT_ORGS``).
#: It names the characters that the model does not see, and the next step.
TRIM_NOTE = ("[cut: {cut:,} of {total:,} characters not shown. "
             "Ask a narrower question or a smaller page.]")
#: The note when the last line of the result follows it (:func:`trim`).
TRIM_NOTE_MIDDLE = ("[cut: the middle of the result is not shown, {cut:,} of {total:,} "
                    "characters. Its last line follows. Ask a narrower question or a "
                    "smaller page.]")
#: The longest last line that :func:`trim` keeps after the note. A page line,
#: an offset line or a ``"more"`` line is short.
TRIM_TAIL_MAX = 300

#: The most characters that the note and the kept last line add to a cut. A
#: result at or under the limit plus this room stays whole, so a cut never
#: makes a result longer and always saves tokens.
TRIM_ROOM = len(TRIM_NOTE_MIDDLE.format(cut=10**12, total=10**12)) + TRIM_TAIL_MAX + 2

#: Task 6399: the key of ``FunctionInvocationContext.metadata`` that holds the
#: full text of a result that :class:`SpillToolResults` cut. Only
#: :class:`KeepForCompute` reads it, so ``compute_run`` reads the whole text.
TRIMMED_KEY = "cc_trimmed_full_text"


def _tail_start(text: str, end: int) -> int:
    """Where the last line of *text* starts, when :func:`trim` may keep it
    after the note. Else -1.

    The line must be short (:data:`TRIM_TAIL_MAX`), not blank, after the
    head (*end*), and outside each frame: no frame is open before it, and it
    holds no marker shape. So a kept line never takes stranger text out of
    its frame (rule 3)."""
    body = text.rstrip("\n")
    start = body.rfind("\n") + 1
    last = body[start:]
    if start < end or not last.strip() or len(last) > TRIM_TAIL_MAX:
        return -1
    if has_marker_shape(last) or _open_frames(body[0:start]):
        return -1
    return start


def trim(text: str, limit: int, hint: str = "") -> str:
    """*text* cut to its head of *limit* characters at most, an END line for
    each open frame (:func:`_framed_head`), one note line, and the last line
    of *text* when :func:`_tail_start` allows it (task 6399).

    The last line often holds the next step: a page line, an ``offset=``
    line or ``"more": true``. With it, the note is :data:`TRIM_NOTE_MIDDLE`,
    else :data:`TRIM_NOTE`. A hint of the tool (DATA-2f) goes on its own line
    before the note. Nothing is stored, so no ref exists.

    A text of at most *limit* + :data:`TRIM_ROOM` characters comes back as it
    was, and so does a text that the cut would not make shorter."""
    if len(text) <= limit + TRIM_ROOM:
        return text
    body, end = _framed_head(text, limit)
    if is_spill_hint(hint):
        body += hint + "\n"
    start = _tail_start(text, end)
    if start < 0:
        out = body + TRIM_NOTE.format(cut=len(text) - end, total=len(text))
    else:
        tail = text.rstrip("\n")[start:]
        note = TRIM_NOTE_MIDDLE.format(cut=len(text) - end - len(tail), total=len(text))
        out = f"{body}{note}\n{tail}"
    return out if len(out) < len(text) else text


def _mcp_client_module() -> str:
    """The module of MAF's MCP client, or ``""`` with no MAF."""
    try:
        from agent_framework import MCPStreamableHTTPTool
    except ImportError:  # pragma: no cover - MAF ships it
        return ""
    return str(getattr(MCPStreamableHTTPTool, "__module__", "") or "")


def _server_made(function: Any) -> bool:
    """True when MAF's MCP client made the callable of *function*.

    MAF builds each tool that it reads from an MCP server with a callable of
    its own (``_make_mcp_tool_caller``), in the module of its MCP client. No
    first-party tool has such a callable. ``api_read`` and ``data_fetch``
    carry the ``_mcp_is_tool`` key for the egress rules, and their callables
    are Metorite's own, so this is False for them. It follows
    ``__wrapped__``, because ``functools.wraps`` keeps the module."""
    module = _mcp_client_module()
    item = getattr(function, "func", None)
    for _ in range(16):
        if not module or item is None:
            return False
        if getattr(item, "__module__", None) == module:
            return True
        item = getattr(item, "__wrapped__", None)
    return False


def _cut_source(function: Any) -> bool:
    """True for a tool whose result the cut may cut: a tool of an outside MCP
    server (task 6399). Each of these must hold:

    * it carries the MCP shape (``egress._from_mcp``),
    * it is not an MCP loader (:data:`MCP_LOADER_KEY`),
    * MAF's MCP client made its callable (:func:`_server_made`).

    The marker alone is not enough: a first-party tool such as ``api_read``
    sets it for the egress rules, and owner task 5428 bounds its answer. So
    each first-party tool is whole with no mark and no list. A fault of the
    test reads as False, so the result stays whole."""
    if not _from_mcp(function):
        return False
    props = getattr(function, "additional_properties", None)
    if callable(getattr(props, "get", None)) and props.get(MCP_LOADER_KEY) is True:
        return False
    return _server_made(function)


def spill_result(text: str, tool: str, limit: int, *,
                 owner: Any = _MISSING) -> tuple[str, str] | None:
    """``(preview, ref)`` for a tool that holds its own long result, or None.

    WEB-3 (``fetch_page`` with a long file) uses it: the tool knows that its
    text is long before the middleware sees it. It keeps *text* in the SAME
    store, so ``read_tool_result`` reads the rest, and the footer is the
    locator. The text counts as untrusted. It spills only with
    ``TOOL_RESULT_SPILL`` ``on``, for a run that has an org, a member and a
    thread, and for a text that fits the store. Else None, and the tool cuts
    its text as before. The preview is at most *limit* characters, and never
    more than the spill size less a margin, so the middleware does not spill
    the preview again.

    *owner* (CAPS-2) is a key that :func:`owner_key` read earlier from a run
    binding. The executor passes the PARENT's key for a sub-agent answer, so
    the parent reads the ref. With no *owner*, the key of this frame counts.
    A ``None`` owner keeps nothing."""
    from acb_common.settings import tool_result_spill_chars, tool_result_spill_mode

    if tool_result_spill_mode() != "on":
        return None
    if owner is _MISSING:
        owner = _owner_key()
    if owner is None:
        _log.warning("tool_result.spill_unkeyed", tool=tool)
        return None
    ref = _keep(owner, text, True, tool)
    if ref is None:
        return None
    head = max(PREVIEW_FLOOR, min(limit, tool_result_spill_chars() - 1024))
    _log.info("tool_result.size", tool=tool, chars=len(text), tokens=len(text) // 4,
              source="core", untrusted=True, would_spill=True, oversize=False, mode="on")
    return preview(text, ref, head), ref


# ── The middleware ───────────────────────────────────────────────────────────

class SpillToolResults(FunctionMiddleware):
    """Keeps a large result of ONE run and gives the model a preview.

    In ``shadow`` it only logs one ``tool_result.size`` line per result.

    Task 6399: with *trim_chars* above 0 (``SMALL_MESSAGES_CUT_ORGS`` names the
    org of the run), the result of an MCP tool that did not spill and is
    longer than *trim_chars* reaches the model as :func:`trim` gives it. A
    first-party result stays whole (:func:`_cut_source`). The rules of the
    spill hold: the cut runs after ``call_next``, so the number check inside
    read the full text (rule 4), an open frame closes (rule 3), and the
    exempt tools stay whole (rule 5). With 0, the default, the middleware is
    as it was.
    """

    def __init__(self, mode: str, spill_chars: int, preview_chars: int,
                 trim_chars: int = 0) -> None:
        self.mode = mode
        self.spill_chars = spill_chars
        self.preview_chars = preview_chars
        self.trim_chars = trim_chars

    async def process(self, context: Any, call_next: Any) -> None:
        await call_next()
        function = getattr(context, "function", None)
        if function is None:
            return
        name = tool_name(function)
        if name in EXEMPT_TOOLS or _is_delegation(function):
            return
        try:
            text = _plain_text(getattr(context, "result", None))
            if text is None:
                return
            if self.mode == "off":
                # Task 6399: the cut only. With the spill off, no size line
                # and no check of the session, as before the task.
                self._trim(context, function, name, text)
                return
            would = len(text) > self.spill_chars
            oversize = would and _stored_bytes(text) > MAX_TOTAL_BYTES
            untrusted = await _untrusted(function, text) if would else (
                _sync_untrusted(function, text))
            _log.info(
                "tool_result.size", tool=name, chars=len(text),
                tokens=len(text) // 4, source=_source(function),
                untrusted=untrusted, would_spill=would, oversize=oversize,
                mode=self.mode,
            )
            if self.mode == "on" and would and self._spill(
                    context, function, name, text, untrusted):
                return
            self._trim(context, function, name, text)
        except Exception as exc:  # a spill fault leaves the result whole
            _log.warning("tool_result.spill_failed", tool=name, error=type(exc).__name__)

    def _spill(self, context: Any, function: Any, name: str, text: str,
               untrusted: bool) -> bool:
        """Keep *text* and give the model its preview. True when it did."""
        owner = _owner_key()
        if owner is None:
            _log.warning("tool_result.spill_unkeyed", tool=name)
            return False
        ref = _keep(owner, text, untrusted, name)
        if ref is None:  # larger than the byte cap: the result stays whole
            return False
        hint = _spill_hint(function, text)
        context.result = preview(text, ref, self.preview_chars, hint)
        _record_spill(ref, hint)
        return True

    def _trim(self, context: Any, function: Any, name: str, text: str) -> None:
        """Task 6399: cut the result *text* of an MCP tool to :attr:`trim_chars`
        (:func:`_cut_source`, :func:`trim`). A first-party result stays whole.
        The full text goes into the metadata of the call (:data:`TRIMMED_KEY`),
        for :class:`KeepForCompute`. One ``tool_result.trimmed`` line holds
        the counts and no text."""
        if self.trim_chars <= 0 or not _cut_source(function):
            return
        cut = trim(text, self.trim_chars, _spill_hint(function, text))
        if cut == text:
            return
        context.result = cut
        meta = getattr(context, "metadata", None)
        if isinstance(meta, dict):
            meta[TRIMMED_KEY] = text
        _log.info("tool_result.trimmed", tool=name, chars=len(text), sent=len(cut),
                  limit=self.trim_chars)


class ToolResultSpillProvider(ContextProvider):
    """Adds :class:`SpillToolResults` to ONE run of a native MAF agent.

    ``_tool_injection._apply_tool_result_spill`` attaches it first, so the
    middleware is the outermost one. It adds no tool and no instruction.
    *trim_chars* is the cut of task 6399, 0 when it is off.
    """

    def __init__(self, mode: str, spill_chars: int, preview_chars: int,
                 trim_chars: int = 0) -> None:
        super().__init__(SOURCE_ID)
        self.mode = mode
        self.spill_chars = spill_chars
        self.preview_chars = preview_chars
        self.trim_chars = trim_chars

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        context.extend_middleware(
            SOURCE_ID,
            [SpillToolResults(self.mode, self.spill_chars, self.preview_chars,
                              self.trim_chars)],
        )


# ── SBX-19: keep a result as an input of compute_run ─────────────────────────

#: A result of at least this many characters is kept for ``compute_run``. It
#: does not depend on ``TOOL_RESULT_SPILL`` or on the spill size.
NL = chr(10)
COMPUTE_KEEP_MIN = 1
#: The marker line that names the ref. The model passes the ref to the tool.
COMPUTE_MARKER = "[{ref} usable as input of compute_run]"
_SPILL_REF = re.compile(r"\[Stored result (tr_[0-9a-f]{8}):")


_MARKER_LINE = re.compile(r"^\[tr_[0-9a-f]{8} usable as input of compute_run\]$")


def strip_compute_marker(text: str) -> str:
    """*text* without ONE trailing marker line. The model keeps the marker in
    its session. The member never sees it: ``event_translator.tool_result_fields``,
    the one mapping of a tool result for the stream and the saved message,
    calls this."""
    head, sep, last = text.rstrip().rpartition(NL)
    if sep and _MARKER_LINE.match(last.strip()):
        return head
    return "" if _MARKER_LINE.match(text.strip()) else text


def _trimmed_full(context: Any) -> str | None:
    """The full text of a result that the spill cut in THIS call (task 6399),
    or None. Only a cut puts it in the metadata (:data:`TRIMMED_KEY`)."""
    meta = getattr(context, "metadata", None)
    full = meta.get(TRIMMED_KEY) if isinstance(meta, dict) else None
    return full if isinstance(full, str) else None


class KeepForCompute(FunctionMiddleware):
    """Keeps every plain-text result of 1 character to 2 MB as an input of ``compute_run``
    and adds ONE footer line with its ref (rung 6a', ``agent_sandbox.md``).

    It sits OUTSIDE :class:`SpillToolResults`, so it reads the result after
    the spill. A result that the spill already kept and replaced with a
    preview gets the marker for that ref and no second copy. The text is
    kept in the one store, so the owner key, the TTL and the caps are the
    spill's own. It is attached only for an org whose compute flag is on.
    """

    async def process(self, context: Any, call_next: Any) -> None:
        await call_next()
        function = getattr(context, "function", None)
        if function is None:
            return
        name = tool_name(function)
        if name in EXEMPT_TOOLS or name == "compute_run" or _is_delegation(function):
            return
        try:
            text = _plain_text(getattr(context, "result", None))
            if text is None:
                return
            owner = _owner_key()
            if owner is None:
                return
            # Task 6399: the spill cut the result (``SpillToolResults._trim``).
            # The model reads the cut, and ``compute_run`` reads the full text.
            full = _trimmed_full(context)
            if full is not None:
                if not COMPUTE_KEEP_MIN <= len(full) <= MAX_STORED_CHARS:
                    return
                ref = _keep(owner, full, await _untrusted(function, full), name)
                if ref is not None:
                    context.result = text.rstrip(NL) + NL + COMPUTE_MARKER.format(ref=ref)
                return
            ref = None
            # Only the LAST line is the real footer of a spill. A result that
            # quotes an old footer higher up gets its own ref.
            spilled = _SPILL_REF.match(text.rstrip().rsplit(NL, 1)[-1])
            if spilled:
                held = _STORE.get((*owner, spilled.group(1)))
                if held is not None and held.total == len(held.text):
                    ref = spilled.group(1)
                elif held is not None:
                    return  # the spill kept only a part: no marker, no second copy
            if ref is None and COMPUTE_KEEP_MIN <= len(text) <= MAX_STORED_CHARS:
                ref = _keep(owner, text, await _untrusted(function, text), name)
            if ref is None:
                return
            context.result = text.rstrip(NL) + NL + COMPUTE_MARKER.format(ref=ref)
        except Exception as exc:  # a fault leaves the result as it is
            _log.warning("tool_result.compute_keep_failed", tool=name, error=type(exc).__name__)


class KeepForComputeProvider(ContextProvider):
    """Adds :class:`KeepForCompute` to ONE run of a native MAF agent.

    ``_tool_injection._apply_keep_for_compute`` attaches it BEFORE the spill
    provider, so its middleware wraps the spill and reads the preview.
    """

    def __init__(self) -> None:
        super().__init__(COMPUTE_SOURCE_ID)

    async def before_run(
        self, *, agent: Any, session: Any, context: Any, state: dict[str, Any],
    ) -> None:
        context.extend_middleware(COMPUTE_SOURCE_ID, [KeepForCompute()])


# ── The read tool ────────────────────────────────────────────────────────────

def _page_footer(ref: str, start: int, end: int, total: int) -> str:
    if end < total:
        return (
            f"[Stored result {ref}: showed chars {start:,}-{end:,} of {total:,}. "
            f'Call {READ_TOOL}(ref="{ref}", offset={end}) to read on.]'
        )
    return f"[Stored result {ref}: showed chars {start:,}-{end:,} of {total:,}. This is the end.]"


async def read_tool_result(ref: str, offset: int = 0) -> str:
    """Read the next page of a large tool result that was stored.

    A tool result that was too long to show in full ends with a line that
    names its ref. Pass that ref, and the offset that the line gives. Each
    page holds up to 48000 characters. A ref lives for 4 hours in this
    chat only. When it is gone, call the first tool again.

    Args:
        ref: The ref of the stored result, for example tr_3f9c0a1b.
        offset: The first character to read. Start at 0.
    """
    owner = _owner_key()
    key = str(ref or "").strip()
    if owner is None or not _REF.match(key):
        return NOT_FOUND
    try:
        start = int(offset or 0)
    except (TypeError, ValueError):
        return BAD_OFFSET
    if start < 0:
        return BAD_OFFSET
    _sweep(time.monotonic())
    entry = _STORE.get((*owner, key))
    if entry is None:
        return NOT_FOUND
    _STORE.move_to_end((*owner, key))
    stored = len(entry.text)
    start = min(start, stored)
    end = min(start + PAGE_CHARS, stored)
    page = entry.text[start:end]
    footer = _page_footer(key, start, end, entry.total)
    if not entry.untrusted:
        return f"{page}\n{footer}"
    # Stranger text: hold the chat first, then frame the page afresh.
    await mark_untrusted_answer()
    frame = UntrustedFrame.new()
    note = frame.note(branded("This page of a stored tool result comes from outside Metorite."))
    return f"{note}\n{frame.wrap(FRAME_LABEL, page)}\n{footer}"


def _risk(name: str) -> dict[str, bool]:
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS

    return TOOL_ANNOTATIONS[name]


read_tool_result.__tool_risk__ = _risk(READ_TOOL)  # type: ignore[attr-defined]

TOOLS = (read_tool_result,)

__all__ = [
    "COMPUTE_MARKER",
    "DATA_FETCH_HINT",
    "EXEMPT_TOOLS",
    "NOT_FOUND",
    "READ_TOOL",
    "SOURCE_ID",
    "SPILL_HINTS",
    "TOOLS",
    "TRIMMED_KEY",
    "TRIM_NOTE",
    "TRIM_NOTE_MIDDLE",
    "TRIM_ROOM",
    "TRIM_TAIL_MAX",
    "KeepForCompute",
    "KeepForComputeProvider",
    "SpillToolResults",
    "ToolResultSpillProvider",
    "clear_store",
    "is_spill_footer",
    "is_spill_hint",
    "owner_key",
    "peek",
    "peek_entry",
    "preview",
    "read_tool_result",
    "recording_spill",
    "spill_result",
    "strip_compute_marker",
    "trim",
]
