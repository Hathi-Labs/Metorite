"""The gateway app with its routes built, for a test that sends requests with a
time limit (task 6844). A test client that skips the lifespan skips the build of the
startup too, and then the first request passes the 10 s limit of the MCP edge."""
from __future__ import annotations

from typing import Any


def warm(app: Any) -> Any:
    """Build the routes of *app* now, and return it. The second call is free."""
    from gateway.main import _route_paths

    _route_paths(app)
    return app
