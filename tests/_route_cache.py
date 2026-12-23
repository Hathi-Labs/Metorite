"""Build each included FastAPI route once per process, not once per test app.

FastAPI builds the routes of an included router again for each app that includes
it, on the first request. The ``/projects`` router alone takes one to three
seconds, and many tests make a new app for each request session. In
``test_agent_map_r8.py`` that was 226 of 254 seconds (task 5747).

A built route depends on the route and on how the router was included. It does
not depend on the app, except for ``dependency_overrides_provider``. So a second
app gets a copy of the first result with its own provider. Production makes one
app, so nothing there builds a route twice.
"""

from __future__ import annotations

import copy
import dataclasses
from typing import Any

_BUILT = "_built_for_tests"
#: The newest ways to include one route. A test that makes a new dependency for
#: each app never matches an old one, and it must not fill the memory.
_KEEP = 4


def install() -> bool:
    """Put the cache in place. False when FastAPI no longer has this seam."""
    from fastapi import routing

    context_class = getattr(routing, "_EffectiveRouteContext", None)
    build = getattr(context_class, "from_api_route", None)
    if build is None:
        return False

    def from_api_route(*, original_route: Any, include_context: Any) -> Any:
        provider = include_context.dependency_overrides_provider
        how = dataclasses.replace(include_context, dependency_overrides_provider=None)
        built = vars(original_route).setdefault(_BUILT, [])
        first = next((context for known, context in built if known == how), None)
        if first is None:
            first = build(original_route=original_route, include_context=how)
            built.append((how, first))
            del built[:-_KEEP]
        context = copy.copy(first)
        context.dependency_overrides_provider = provider
        return context

    context_class.from_api_route = staticmethod(from_api_route)
    return True
