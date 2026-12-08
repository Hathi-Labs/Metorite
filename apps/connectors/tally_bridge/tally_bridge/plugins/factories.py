"""The factories of each connector kind (CONN-2, ``integrations_console.md`` §3.8.16.2).

For each kind of ``catalog``:

- ``source(settings)`` gives the reader of the local system. It has
  ``is_up``, the state check that the link poll, ``/health`` and the tray use.
- ``build_mcp(source, live, copy)`` gives the FastMCP server of the read tools.

Each factory imports its reader and its tools inside its body, so an import of
this module loads no reader and no tools. Only the entry point (``__main__.py``)
imports this module (CONN-D2). It imports no transport and no setup page
(CONN-D3). BC-OP-4b (task 5609) adds the Business Central factories.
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
    source: Callable[[Any], Any]
    build_mcp: Callable[[Any, Any, Any], Any]


def _tally_source(settings: Any) -> Any:
    from tally_bridge.reader import TallyClient

    return TallyClient(settings.tally_url, settings.tally_timeout_s)


def _tally_mcp(source: Any, live: Any, copy: Any) -> Any:
    from tally_bridge.tools import build_read_server

    return build_read_server(source, live, copy)


_FACTORIES: dict[str, Factories] = {
    "tally": Factories("tally", _tally_source, _tally_mcp),
}


def for_kind(kind: str, system: str | None = None) -> Factories:
    """The factories of *kind* on *system* (this system by default). Raises
    ``PluginError`` with one plain sentence, as ``catalog.get`` does."""
    catalog.get(kind, catalog.this_system() if system is None else system)
    found = _FACTORIES.get(kind)
    if found is None:
        raise PluginError(f"This program has no reader for the connector kind {kind!r}.")
    return found


def source(settings: Any) -> Any:
    """The reader of the local system of ``settings.kind``."""
    return for_kind(settings.kind).source(settings)


__all__ = ["Factories", "PluginError", "for_kind", "source"]
