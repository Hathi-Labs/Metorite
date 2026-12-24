"""The plug-ins of the connector (CONN-2, ``integrations_console.md`` §3.8.16.2).

``catalog`` is the pure table of the kinds. ``factories`` builds the reader
and the MCP app of a kind, and only the entry point (``__main__.py``) imports
it. This file imports neither, so ``settings.py`` can import the catalog with
no import cycle (CONN-D2, CONN-D3).
"""
