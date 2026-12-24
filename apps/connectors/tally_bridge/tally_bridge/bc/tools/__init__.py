"""The MCP tools of the Business Central kind (BC-OP-3, §3.8.15.5).

They call the BC reader (``bc/reader/``) and know nothing of HTTP, the
transport or the setup page. They import only ``bc/reader/``, ``settings``
and ``tools/base.py`` (BC-D7, BC-D8). ``guard.py`` maps the BC errors to
plain sentences.
"""

from tally_bridge.bc.tools.server import build_bc_server

__all__ = ["build_bc_server"]
