"""The sign-in check of a route runs before its body is read (task 7071, step A).

:class:`KeyFirst` is the route class of the app. It runs each check that needs no body
first. A check runs once for each request, but for a slow body.

⚠️ A key, a role or a seat can end while a slow body arrives. So a check that is older
than :data:`FRESH_SECONDS` when the body is here runs one more time.

Fence: ``tests/unit/test_customer_console_key_first.py``. It walks the routes of the app.
"""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Request, Response
from fastapi.dependencies.models import Dependant
from fastapi.dependencies.utils import solve_dependencies
from fastapi.exceptions import RequestValidationError

from customer_console.short_errors import ShortErrors

_STATE = "customer_console.key_first"
#: A usual body is here at once. A slower one makes its check run again.
FRESH_SECONDS = 5.0


def needs_body(part: Dependant) -> bool:
    return bool(part.body_params) or any(needs_body(p) for p in part.dependencies)


def _refuse_open_ended(part: Dependant) -> None:
    """The early run gives back values only, so it would lose these."""
    # A check can also be an object, and then its `__call__` is the function.
    calls = (part.call, getattr(part.call, "__call__", None))  # noqa: B004
    if (
        any(inspect.isgeneratorfunction(c) or inspect.isasyncgenfunction(c) for c in calls)
        or part.response_param_name
        or part.background_tasks_param_name
    ):
        raise TypeError(
            f"{getattr(part.call, '__qualname__', part.call)} yields, or takes a Response or "
            "BackgroundTasks. A check that runs before the body can do none of these."
        )
    for inner in part.dependencies:
        _refuse_open_ended(inner)


def _calls(part: Dependant) -> set[Any]:
    return {part.call}.union(*(_calls(inner) for inner in part.dependencies))


def _refuse_shared(early: list[Dependant], late: list[Dependant]) -> None:
    """A check that a late part needs too would run twice, and count a wrong key twice."""
    both = set().union(*map(_calls, early)) & set().union(*map(_calls, late))
    if both:
        raise TypeError(f"{both} runs before the body, and again in a part that reads the body.")


def _kept(
    name: str | None, check: Callable[[Request], Coroutine[Any, Any, None]]
) -> Callable[[Request], Coroutine[Any, Any, Any]]:
    async def kept(request: Request) -> Any:
        if asyncio.get_running_loop().time() - request.scope[_STATE][0] > FRESH_SECONDS:
            await check(request)
        return request.scope[_STATE][1].get(name)

    return kept


class KeyFirst(ShortErrors):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        real = self.dependant
        early = [part for part in real.dependencies if not needs_body(part)]
        if not self.body_field or not early:
            return super().get_route_handler()
        for part in early:
            _refuse_open_ended(part)
        _refuse_shared(early, [part for part in real.dependencies if needs_body(part)])
        checks = Dependant(call=real.call, path=real.path, dependencies=early)

        async def check(request: Request) -> None:
            solved = await solve_dependencies(
                request=request,
                dependant=checks,
                dependency_overrides_provider=self.dependency_overrides_provider,
                async_exit_stack=request.scope["fastapi_inner_astack"],
                embed_body_fields=False,
            )
            if solved.errors:
                raise RequestValidationError(solved.errors)
            request.scope[_STATE] = (asyncio.get_running_loop().time(), solved.values)

        # The route gets the stored answers, and a check with no name keeps its place for
        # the second run. A shallow copy: `ShortErrors` bounds the body fields later, and
        # the copy must share them.
        after = [
            part if needs_body(part) else Dependant(
                call=_kept(part.name, check), name=part.name, path=part.path,
                request_param_name="request")
            for part in real.dependencies
        ]
        self.dependant = dataclasses.replace(real, dependencies=after)
        try:
            inner = super().get_route_handler()
        finally:
            self.dependant = real  # The walks and the overrides see the true checks.

        async def handler(request: Request) -> Response:
            await check(request)
            return await inner(request)

        return handler
