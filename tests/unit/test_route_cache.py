"""The route cache of the test set-up changes the speed of a test app only.

It covers ``tests/_route_cache.py`` (task 5747).
"""

from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException, routing
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from tests import _route_cache

#: This module, for an annotation with a dotted name.
here = sys.modules[__name__]


def _who() -> str:
    return "nobody"


def _refuse() -> None:
    raise HTTPException(status_code=403)


@pytest.fixture
def router() -> APIRouter:
    inner = APIRouter(prefix="/inner")

    @inner.get("/{number}")
    def read(number: int, who: Annotated[str, Depends(_who)]) -> dict[str, object]:
        return {"number": number, "who": who}

    outer = APIRouter(prefix="/outer")
    outer.include_router(inner)
    return outer


def _app(router: APIRouter, who: str | None = None, **how) -> TestClient:
    app = FastAPI()
    app.include_router(router, **how)
    if who is not None:
        app.dependency_overrides[_who] = lambda: who
    return TestClient(app)


@pytest.fixture
def builds(monkeypatch) -> list[str]:
    """The path of each route that FastAPI builds."""
    seen: list[str] = []
    real = routing._populate_api_route_state

    def count(route, path, *args, **kwargs):
        seen.append(path)
        return real(route, path, *args, **kwargs)

    monkeypatch.setattr(routing, "_populate_api_route_state", count)
    return seen


def test_the_seam_of_fastapi_is_still_there() -> None:
    """A FastAPI release that moves it makes the suite slow again, with no error."""
    assert inspect.getmodule(routing._EffectiveRouteContext.from_api_route) is _route_cache


def test_a_second_app_does_not_build_the_route_again(router, builds) -> None:
    assert _app(router).get("/outer/inner/7").status_code == 200
    assert set(builds) == {"/outer/inner/{number}"}
    builds.clear()
    for _ in range(3):
        assert _app(router).get("/outer/inner/7").json() == {"number": 7, "who": "nobody"}
    assert builds == []


def test_each_app_keeps_its_own_overrides(router) -> None:
    ann, plain, ben = _app(router, "ann"), _app(router), _app(router, "ben")
    for client, who in ((ann, "ann"), (ben, "ben"), (plain, "nobody"), (ann, "ann")):
        assert client.get("/outer/inner/7").json()["who"] == who


def test_an_override_that_comes_after_a_request_still_counts(router) -> None:
    client = _app(router)
    assert client.get("/outer/inner/7").json()["who"] == "nobody"
    client.app.dependency_overrides[_who] = lambda: "late"
    assert client.get("/outer/inner/7").json()["who"] == "late"


def test_another_way_to_include_the_router_is_another_route(router) -> None:
    assert _app(router).get("/outer/inner/7").status_code == 200
    guarded = _app(router, dependencies=[Depends(_refuse)])
    assert guarded.get("/outer/inner/7").status_code == 403
    moved = _app(router, prefix="/v2")
    assert moved.get("/v2/outer/inner/7").status_code == 200
    assert moved.get("/outer/inner/7").status_code == 404
    assert _app(router).get("/outer/inner/7").status_code == 200


def test_a_route_that_is_added_later_is_served(router) -> None:
    client = _app(router)
    assert client.get("/outer/late").status_code == 404
    router.add_api_route("/late", lambda: "here")
    assert client.get("/outer/late").json() == "here"


def _gate() -> None:
    raise HTTPException(status_code=403)


def _guarded(gate: Annotated[None, Depends(_gate)]) -> str:
    return "in"


def _guarded_by_a_dotted_name(gate: Annotated[None, Depends(here._gate)]) -> str:
    return "in"


def _guarded_by_a_quoted_name(gate: "Annotated[None, Depends(_gate)]") -> str:  # noqa: UP037
    return "in"


class _GuardedInNew:
    def __new__(cls, gate: Annotated[None, Depends(_gate)]) -> _GuardedInNew:
        return super().__new__(cls)


def _behind_a_class(inner: Annotated[object, Depends(_GuardedInNew)]) -> str:
    return "in"


def _behind_a_guard(inner: Annotated[str, Depends(_guarded)]) -> str:
    return inner


@pytest.mark.parametrize(
    "endpoint",
    [
        _guarded,
        _behind_a_guard,
        _guarded_by_a_dotted_name,
        _guarded_by_a_quoted_name,
        _behind_a_class,
    ],
)
@pytest.mark.parametrize("patched_first", [True, False])
def test_a_patch_of_a_name_in_the_route_module_counts_and_ends(
    monkeypatch, endpoint, patched_first
) -> None:
    """FastAPI reads the name ``_gate`` again for each app. A guard that a test
    switched off must not stay off for the next test."""
    router = APIRouter()
    router.add_api_route("/x", endpoint)
    if not patched_first:
        assert _app(router).get("/x").status_code == 403
    with monkeypatch.context() as patch:
        patch.setattr(here, "_gate", lambda: None)
        assert _app(router).get("/x").status_code == 200
    assert _app(router).get("/x").status_code == 403


def test_a_guard_that_is_added_to_the_route_counts(router) -> None:
    assert _app(router).get("/outer/inner/7").status_code == 200
    (route,) = router.routes[0].original_router.routes
    route.dependencies.append(Depends(_refuse))
    assert _app(router).get("/outer/inner/7").status_code == 403


def test_two_routers_that_share_a_route_keep_their_own_defaults() -> None:
    as_json, as_text = APIRouter(), APIRouter(default_response_class=PlainTextResponse)
    as_json.add_api_route("/x", lambda: "here")
    as_text.routes.extend(as_json.routes)
    assert _app(as_json).get("/x").text == '"here"'
    assert _app(as_text).get("/x").text == "here"


def test_a_bad_value_is_still_refused(router) -> None:
    _app(router).get("/outer/inner/7")
    assert _app(router).get("/outer/inner/seven").status_code == 422


def test_the_cache_of_a_route_stays_small(router) -> None:
    for number in range(9):
        client = _app(router, prefix=f"/v{number}")
        assert client.get(f"/v{number}/outer/inner/7").status_code == 200
    (route,) = router.routes[0].original_router.routes
    assert len(vars(route)[_route_cache._BUILT]) == _route_cache._KEEP


def test_the_shared_conftest_loads_without_fastapi() -> None:
    """The Windows connector jobs run with the connector's own dependencies.

    FastAPI is not one of them. On 2026-12-24 each of those jobs stopped at the
    load of ``tests/conftest.py`` for this reason.
    """
    code = (
        "import sys\n"
        "sys.modules['fastapi'] = None\n"
        "import tests.conftest\n"
        "from tests import _route_cache\n"
        "assert _route_cache.install() is False\n"
    )
    ran = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert ran.returncode == 0, ran.stderr
