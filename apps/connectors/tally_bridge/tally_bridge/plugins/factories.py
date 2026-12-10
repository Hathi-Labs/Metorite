"""The factories of each connector kind (CONN-2, ``integrations_console.md`` §3.8.16.2).

For each kind of ``catalog``:

- ``source(settings, credentials)`` gives the reader of the local system. It
  has ``is_up``, the state check that the link poll, ``/health`` and the tray
  use. *credentials* is the store of the sign-in of a kind that needs one,
  such as the BC key (``linkcli.bc_store``), or None. Tally needs none.
- ``build_mcp(source, live, copy)`` gives the FastMCP server of the read tools.
- ``local_copy`` is True when the kind keeps the local copy of TLY-4. The
  copy reads through the Tally reader, so only Tally has it.

The kind ``catalog.UNSET`` ("not chosen yet") has a source that is always
down and an MCP app with no tools. The setup page and ``/health`` still serve,
so the person can choose a kind.

Each factory imports its reader and its tools inside its body, so an import of
this module loads no reader and no tools. Only the entry point (``__main__.py``)
imports this module (CONN-D2). It imports no transport and no setup page
(CONN-D3). BC-OP-4b (task 5609) adds the Business Central factories: the BC
reader of ``bc/reader/`` signs in with the stored credential, and
``bc.tools.build_bc_server`` serves its tools. BC keeps no local copy.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from tally_bridge.plugins import catalog
from tally_bridge.plugins.catalog import PluginError


@dataclass(frozen=True)
class Factories:
    kind: str
    source: Callable[..., Any]
    build_mcp: Callable[[Any, Any, Any], Any]
    local_copy: bool


def _tally_source(settings: Any, credentials: Any = None) -> Any:
    from tally_bridge.reader import TallyClient

    return TallyClient(settings.tally_url, settings.tally_timeout_s)


def _tally_mcp(source: Any, live: Any, copy: Any) -> Any:
    from tally_bridge.tools import build_read_server

    return build_read_server(source, live, copy)


class _UnsetSource:
    """The source of the kind UNSET: no local system, so it is always down."""

    async def is_up(self) -> bool:
        return False


def _unset_source(settings: Any, credentials: Any = None) -> Any:
    return _UnsetSource()


def _unset_mcp(source: Any, live: Any, copy: Any) -> Any:
    """An MCP app with no tools."""
    from mcp.server.fastmcp import FastMCP

    return FastMCP(name="unset")


def _bc_source(settings: Any, credentials: Any = None) -> Any:
    """The BC reader (BC-OP-2). It reads *settings* at each call, so the entry
    point passes the live settings. It signs in with the credential of
    *credentials* at each request. With no store, it signs in with nothing,
    and BC reads as down."""
    from tally_bridge.bc.credentials import MemoryBcStore, StoredSignIn
    from tally_bridge.bc.reader import BcClient

    store = credentials if credentials is not None else MemoryBcStore()
    return BcClient(settings, StoredSignIn(store))


def _bc_mcp(source: Any, live: Any, copy: Any) -> Any:
    """The BC read tools (BC-OP-3). BC has no local copy, so *copy* is unused."""
    from tally_bridge.bc.tools import build_bc_server

    return build_bc_server(source, live)


_FACTORIES: dict[str, Factories] = {
    catalog.UNSET: Factories(catalog.UNSET, _unset_source, _unset_mcp, local_copy=False),
    "tally": Factories("tally", _tally_source, _tally_mcp, local_copy=True),
    # §3.8.15.1 BC-D1: one more kind of the same program. No local copy (TLY-4
    # copies Tally only).
    "business-central": Factories("business-central", _bc_source, _bc_mcp, local_copy=False),
}


def for_kind(kind: str, system: str | None = None) -> Factories:
    """The factories of *kind* on *system* (this system by default). Raises
    ``PluginError`` with one plain sentence, as ``catalog.get`` does."""
    catalog.get(kind, catalog.this_system() if system is None else system)
    found = _FACTORIES.get(kind)
    if found is None:
        raise PluginError(f"This program has no reader for the connector kind {kind!r}.")
    return found


def source(settings: Any, credentials: Any = None) -> Any:
    """The reader of the local system of ``settings.kind``."""
    return for_kind(settings.kind).source(settings, credentials)


__all__ = ["Factories", "PluginError", "for_kind", "source"]
