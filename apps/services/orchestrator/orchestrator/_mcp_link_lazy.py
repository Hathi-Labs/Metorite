"""The deferred connect of a ``link`` server in the chat (task 7228).

A ``link`` row is a program on a customer's machine (``integrations_console.md``
§3.8.3). Each MCP message of its connect goes down the link and back, so the
attach made each chat turn wait 6 to 10 s, also a turn that needs no tool of
the program. With ``MCP_LINK_LAZY_ORGS`` on, for the org of the run:

1. **The first attach is live.** Its answers (the capabilities, the
   instructions and the tool list) stay in the memory of this process
   (:data:`_KEPT`), under a key that holds the org.
2. **A later attach sends nothing.** The tool loads its functions from the kept
   answers (:class:`KeptSession`). The model sees the same tools.
3. **The first call connects.** :class:`LinkWake` makes the live connect, with
   the same budgets, retry and guard as an attach, and reads the LIVE list.

**A kept list never lets a call through that the live list refuses.** The wake
runs BEFORE ``McpPermissionGate``. The gate then decides on the live hints. A
tool that the live list does not hold, or holds in another form, does not run.
The gate reads the hints of the LIVE tool, and each call compares the newest
live list. So a list that changes in the middle of a run counts at once. The
description and the titles may differ, because no rule reads them. The gate, the
breaker and the read-only key do not change.

**The breaker** (CSY-12) counts a real connect only. An attach from memory
writes no health. A wake writes the outcome that an attach would write. A
server whose breaker is in ``probe`` attaches live, because that connect is the
one try of the window. A wake that fails drops the kept answers, so the next
turn attaches live. A tool that changed keeps the program on the live attach for
:data:`CHANGED_TTL_S`, so a program whose list changes often fails once in that
time, and not on each second turn. A list that a live tool loads again in its
run drops the kept answers too.

The log lines hold names, counts and times. They hold no text of the program.
Fence (R7): ``tests/unit/test_mcp_link_lazy.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger

_log = get_logger("orchestrator.mcp_link_lazy")

#: Seconds that the kept answers of one program serve an attach. The live list
#: is read before each first call, so an old list costs a refused call at most.
KEPT_TTL_S = 12 * 60 * 60.0
#: Seconds that a program attaches live after one of its tools changed.
CHANGED_TTL_S = 60 * 60.0
#: The most programs that one process keeps. The oldest goes first.
KEPT_MAX = 256

#: The key of the kept answers. Only ``_maf_mcp._connect_server`` sets it, on
#: a ``link`` tool of an org that the flag holds.
KEY = "_t7228_link_key"
#: The pages of the newest live ``tools/list`` load that ENDED, as a tuple.
PAGES = "_t7228_link_pages"
#: The :class:`Kept` that a deferred tool attached from.
KEPT = "_t7228_link_kept"
#: The :class:`LinkWake` of a deferred tool.
WAKE = "_t7228_link_wake"

NOT_REACHED_TEXT = (
    "[{server} did not answer, so {tool} did not run and there is no data from it. "
    "Do not call a tool of {server} again in this answer. Tell the member that the "
    "connection to {server} did not answer, and that they can ask again.]"
)
CHANGED_TEXT = (
    "[{tool} did not run. {server} changed this tool after the chat read its list. "
    "Do not call {tool} again in this answer. Tell the member to send the question "
    "again. The next answer reads the new list.]"
)


@dataclass(frozen=True)
class Kept:
    """What one live connect of a program answered."""

    stored: float
    capabilities: Any
    instructions: str | None
    listed: Any  # one ``ListToolsResult`` with every tool


#: key -> when a tool of the program was found changed. It attaches live since.
_CHANGED: dict[tuple[str, ...], float] = {}
#: key -> the kept answers. The key holds the org, so no org reads another's.
_KEPT: dict[tuple[str, ...], Kept] = {}


def recall(key: tuple[str, ...]) -> Kept | None:
    """The fresh kept answers of *key*, or None. A stale entry leaves. None too
    for a program that :func:`found_changed` named in the last CHANGED_TTL_S."""
    changed = _CHANGED.get(key)
    if changed is not None:
        if time.monotonic() - changed < CHANGED_TTL_S:
            return None
        _CHANGED.pop(key, None)
    kept = _KEPT.get(key)
    if kept is not None and time.monotonic() - kept.stored >= KEPT_TTL_S:
        _KEPT.pop(key, None)
        return None
    return kept


def forget(key: tuple[str, ...]) -> None:
    _KEPT.pop(key, None)


def found_changed(key: tuple[str, ...]) -> None:
    """The live list does not back a tool that the chat attached from memory."""
    forget(key)
    _CHANGED.pop(key, None)
    while len(_CHANGED) >= KEPT_MAX:
        _CHANGED.pop(next(iter(_CHANGED)))
    _CHANGED[key] = time.monotonic()


def watch_list(tool: Any, session: Any) -> None:
    """Record each live list page of *session* on *tool*, and skip one ping.

    It acts only on a tool with :data:`KEY`. It sits UNDER the caps of
    ``_cap_list_tools``. MAF pings before each list page. The ping before the
    first page of a new session is one more trip down the link, and the session
    answered ``initialize`` just now, so that one sends nothing."""
    if getattr(tool, "__dict__", {}).get(KEY) is None or isinstance(session, KeptSession):
        return
    real_list = getattr(session, "list_tools", None)
    real_ping = getattr(session, "send_ping", None)
    if real_list is None or getattr(real_list, "__t7228_watched__", False):
        return
    fresh = [True]
    pages: list[Any] = []

    async def _list(*args: Any, **kwargs: Any) -> Any:
        fresh[0] = False
        params = kwargs.get("params", args[0] if args else None)
        if getattr(params, "cursor", None) is None:
            pages.clear()
        result = await real_list(*args, **kwargs)
        pages.append(result)
        if not getattr(result, "nextCursor", None):
            if tool.__dict__.get(PAGES) is not None:  # a reload in the run
                forget(tool.__dict__[KEY])
            tool.__dict__[PAGES] = tuple(pages)
        return result

    async def _ping(*args: Any, **kwargs: Any) -> Any:
        if fresh[0]:
            fresh[0] = False
            from mcp import types

            return types.EmptyResult()
        return await real_ping(*args, **kwargs)  # type: ignore[misc]

    _list.__t7228_watched__ = True  # type: ignore[attr-defined]
    with contextlib.suppress(AttributeError, TypeError):
        session.list_tools = _list
        if real_ping is not None:
            session.send_ping = _ping


def keep(key: tuple[str, ...], tool: Any, instructions: str | None) -> Kept | None:
    """Keep what the live connect of *tool* answered, and return it.

    A list that did not end, or an answer that does not copy, is not kept. Then
    the old entry goes too, so the next turn attaches live."""
    forget(key)
    pages = list(getattr(tool, "__dict__", {}).get(PAGES) or [])
    capabilities = getattr(tool, "_server_capabilities", None)
    if not pages or capabilities is None:
        return None
    try:
        items = [item for page in pages for item in page.tools]
        listed = pages[0].model_copy(update={"tools": items, "nextCursor": None}, deep=True)
        kept = Kept(time.monotonic(), capabilities.model_copy(deep=True), instructions, listed)
    except Exception as exc:  # the class only
        _log.warning("mcp.link_not_kept", error=type(exc).__name__)
        return None
    while len(_KEPT) >= KEPT_MAX:
        _KEPT.pop(next(iter(_KEPT)))
    _KEPT[key] = kept
    return kept


class KeptSession:
    """The MCP session of a deferred tool. It answers from *kept* and sends nothing.

    MAF reads these names of a session that a tool already holds: the request
    count (not 0, so it sends no ``initialize``), the capabilities, the ping,
    the list and the log level. A call has no answer here. It goes to the live
    tool of :class:`LinkWake`."""

    _request_id = 1

    def __init__(self, kept: Kept) -> None:
        self._kept = kept
        self._server_capabilities = kept.capabilities.model_copy(deep=True)

    async def list_tools(self, *_args: Any, **_kwargs: Any) -> Any:
        return self._kept.listed.model_copy(deep=True)

    async def send_ping(self, *_args: Any, **_kwargs: Any) -> Any:
        from mcp import types

        return types.EmptyResult()

    async def set_logging_level(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    async def call_tool(self, *_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("a deferred link tool has no live session")


def _forms(pages: Any) -> dict[str, str]:
    """The form of each tool on *pages*, by name: its schema, its hints and each
    other field. Its own description and titles are left out, because a program
    may write a date or a count there, and no rule reads them. A name that is
    listed twice has no form."""
    forms: dict[str, str] = {}
    twice: set[str] = set()
    for item in (item for page in pages for item in page.tools):
        if item.name in forms:
            twice.add(item.name)
        form = item.model_dump(mode="json", by_alias=True, exclude={
            "description": True, "title": True, "annotations": {"title"}})
        forms[item.name] = json.dumps(form, sort_keys=True)
    return {name: form for name, form in forms.items() if name not in twice}


class LinkWake:
    """The one live connect of ONE deferred tool of ONE run.

    *connect* makes the live connect and gives the live tool, or None after it
    logged and recorded the fault. *adopt* ties the hints of the deferred tool to
    the live tool. *drop* runs when a tool changed (:func:`found_changed`). *shown* writes a tool name as
    text of Metorite, because the program chose the name. Calls that start
    together share one connect. A connect that failed is not tried again in the
    run, as an attach is not."""

    def __init__(self, server: str, kept: Kept,
                 connect: Callable[[], Awaitable[Any | None]],
                 adopt: Callable[[Any], None], drop: Callable[[], None],
                 shown: Callable[[str], str]) -> None:
        self.server = server
        self.live: Any = None
        self._kept = _forms([kept.listed])
        self._read: tuple[Any, dict[str, str]] = ((), {})
        self._connect = connect
        self._adopt = adopt
        self._drop = drop
        self._shown = shown
        self._failed = False
        self._lock = asyncio.Lock()

    async def refusal(self, remote: str) -> str | None:
        """None when *remote* may go on to the gate, else the text of the answer.

        The first call connects. A Stop goes up, and the connect closed what it
        opened."""
        async with self._lock:
            if self.live is None and not self._failed:
                await self._open()
        if self._failed:
            return NOT_REACHED_TEXT.format(server=self.server, tool=self._shown(remote))
        if not self._same(remote):
            _log.warning("mcp.link_tool_changed", name=self.server, tool=self._shown(remote))
            self._drop()
            return CHANGED_TEXT.format(server=self.server, tool=self._shown(remote))
        return None

    def _same(self, remote: str) -> bool:
        """True when the NEWEST live list holds *remote* in its kept form."""
        pages = self.live.__dict__.get(PAGES) or ()
        if self._read[0] is not pages:
            self._read = (pages, _forms(pages))
        form = self._read[1].get(remote)
        return form is not None and form == self._kept.get(remote)

    async def _open(self) -> None:
        started = time.monotonic()
        live = await self._connect()
        if live is None:
            self._failed = True
        else:
            self._adopt(live)
            self.live = live
        _log.info("mcp.link_wake", name=self.server, connected=not self._failed,
                  connect_ms=round((time.monotonic() - started) * 1000),
                  changed=0 if self._failed else sum(not self._same(n) for n in self._kept))


def wake_of(tool: Any) -> LinkWake | None:
    """The wake of a deferred tool, or None for every other tool."""
    wake = getattr(tool, "__dict__", {}).get(WAKE)
    return wake if isinstance(wake, LinkWake) else None


__all__ = ["CHANGED_TEXT", "CHANGED_TTL_S", "KEPT", "KEPT_MAX", "KEPT_TTL_S", "KEY", "NOT_REACHED_TEXT", "PAGES",
           "WAKE", "Kept", "KeptSession", "LinkWake", "forget", "found_changed", "keep", "recall", "wake_of",
           "watch_list"]
