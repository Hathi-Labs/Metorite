"""Build each included FastAPI route once per process, not once per test app.

FastAPI builds the routes of an included router again for each app that includes
it, on the first request. The ``/projects`` router alone takes one to three
seconds, and many tests make a new app for each request session. In
``test_agent_map_r8.py`` that was 226 of 254 seconds (task 5747).

A second app gets a copy of the first result, with its own
``dependency_overrides_provider``. The copy is used only when a new build would
give the same: the same router, included in the same way, the same fields of the
route, and the same object behind each name in a text annotation. So a test may
patch ``get_current_user`` in a route module, and the next app sees it. Production
makes one app, so nothing there builds a route twice.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import inspect
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

_BUILT = "_built_for_tests"
#: The newest ways to include one route. A test that makes a new dependency for
#: each app never matches an old one, and it must not fill the memory.
_KEEP = 4
_ABSENT = object()

#: What ``from_api_route`` reads from the route itself.
_FIELDS = (
    "path",
    "endpoint",
    "response_model",
    "status_code",
    "tags",
    "dependencies",
    "summary",
    "description",
    "response_description",
    "responses",
    "deprecated",
    "methods",
    "operation_id",
    "response_model_include",
    "response_model_exclude",
    "response_model_by_alias",
    "response_model_exclude_unset",
    "response_model_exclude_defaults",
    "response_model_exclude_none",
    "include_in_schema",
    "response_class",
    "name",
    "callbacks",
    "openapi_extra",
    "generate_unique_id_function",
    "strict_content_type",
    "stream_item_type",
)


class _Built(NamedTuple):
    how: Any
    fields: tuple[Any, ...]
    names: tuple[tuple[dict[str, Any], str, Any], ...]
    context: Any

    def fits(self, route: Any, how: Any) -> bool:
        return (
            self.how.included_router is how.included_router
            and self.how == how
            and self.fields == tuple(getattr(route, name) for name in _FIELDS)
            and all(_value(space, path) is value for space, path, value in self.names)
        )


def _calls(dependant: Any) -> Iterator[Callable[..., Any]]:
    """Each function whose signature FastAPI read for this route."""
    if dependant.call is not None:
        yield dependant.call
    for child in dependant.dependencies:
        yield from _calls(child)


def _dotted(text: str) -> Iterator[str]:
    """Each name of an annotation in full: ``Depends`` and ``deps.gate``. A quoted
    text inside the text counts too."""
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError:  # a plain string, such as a value of Literal["in progress"]
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield from _dotted(node.value)
        elif isinstance(node, ast.Name | ast.Attribute):
            path = ast.unparse(node)
            if path.replace(".", "").isidentifier():
                yield path


def _value(space: dict[str, Any], path: str) -> Any:
    first, *rest = path.split(".")
    value = space.get(first, _ABSENT)
    for name in rest:
        value = getattr(value, name, _ABSENT)
    return value


def _names(call: Any) -> Iterator[tuple[dict[str, Any], str, Any]]:
    """Each module name in the text annotations of ``call``, and its object now.

    FastAPI resolves such a text again for each build.
    """
    call = getattr(call, "func", call)  # functools.partial
    calls = [call.__init__, call.__new__] if inspect.isclass(call) else [call]
    for one in calls:
        if not inspect.isroutine(one):
            one = type(one).__call__
        one = inspect.unwrap(one)
        space = getattr(one, "__globals__", None)
        if space is None:
            continue
        for note in getattr(one, "__annotations__", {}).values():
            if isinstance(note, str):
                for path in _dotted(note):
                    yield space, path, _value(space, path)


def install() -> bool:
    """Put the cache in place. False when FastAPI is absent or lacks this seam.

    The Windows connector jobs run these tests with the connector's own
    dependencies, and FastAPI is not one of them.
    """
    try:
        from fastapi import routing
    except ModuleNotFoundError as missing:
        if missing.name != "fastapi":
            raise
        return False

    context_class = getattr(routing, "_EffectiveRouteContext", None)
    build = getattr(context_class, "from_api_route", None)
    if build is None:
        return False

    def from_api_route(*, original_route: Any, include_context: Any) -> Any:
        provider = include_context.dependency_overrides_provider
        how = dataclasses.replace(include_context, dependency_overrides_provider=None)
        built = vars(original_route).setdefault(_BUILT, [])
        first = next((b.context for b in built if b.fits(original_route, how)), None)
        if first is None:
            first = build(original_route=original_route, include_context=how)
            fields = tuple(copy.copy(getattr(original_route, name)) for name in _FIELDS)
            # Many calls of one route share a module, so keep each name once.
            seen = {
                (id(space), path): (space, path, value)
                for call in _calls(first.dependant)
                for space, path, value in _names(call)
            }
            names = tuple(seen.values())
            built.append(_Built(how, fields, names, first))
            del built[:-_KEEP]
        context = copy.copy(first)
        context.dependency_overrides_provider = provider
        return context

    context_class.from_api_route = staticmethod(from_api_route)
    return True
