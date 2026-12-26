"""The gateway app with its routes built, for a test that sends requests with a
time limit (task 6844).

FastAPI builds the routes of an included router at the first request. The gateway has
about 1,500, so the first request of a test process takes 8 to 12 s on a busy box. The
MCP edge gives up after 10 s and answers "Metorite is busy". On a real box the
``/health`` probe of the release builds the routes before a member comes. A test client
sends no probe."""
from __future__ import annotations

from typing import Any


def warm(app: Any) -> Any:
    """Build the routes of *app* now, and return it. The second call is free."""
    from gateway.main import _route_paths

    _route_paths(app)
    return app
