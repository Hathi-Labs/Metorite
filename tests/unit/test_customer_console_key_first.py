"""Task 7071, step A: the sign-in check of the Console runs before the body is read.

The failure modes:

  1. **A route reads its body before its check.** So for each route with a check in its
     headers, a wrong key gets its refusal and no byte is read.
  2. **A check runs twice**, and then one wrong key counts as two guesses.
  3. **A new check needs the end of the request**, and the early run would lose that.
"""
from __future__ import annotations

import asyncio
import json
from typing import Annotated, Any

import pytest

pytest.importorskip("fastapi")
from customer_console import key_first
from customer_console import main as console
from customer_console.key_first import KeyFirst, needs_body
from fastapi import BackgroundTasks, Body, Depends, FastAPI, Header, HTTPException, Response
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

#: No check in the headers, or the sign-in of staff, whose route class reads the body
#: first and 16 KB at most (`_PasskeySigninRoute`). The limit of a body holds for each.
BODY_FIRST = {
    "/operators/session", "/operators/signin/code", "/operators/signin/code/verify",
    "/operators/signin/passkey/register/verify", "/operators/signin/passkey/verify",
    "/operators/{operator_id}/passkeys/reset",
    "/billing/webhooks/razorpay",
}
ROUTES = [r for r in console.app.routes if isinstance(r, APIRoute) and r.body_field]


def _call(app, path: str, method: str = "POST") -> tuple[int, int]:
    """The status, and how often the app asked for the body, which never comes."""
    asked = 0
    got: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        nonlocal asked
        asked += 1
        raise AssertionError("the body was read before the check")

    async def send(message: dict[str, Any]) -> None:
        got.append(message)

    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
        "path": path, "raw_path": path.encode(), "root_path": "", "scheme": "http",
        "query_string": b"", "client": ("127.0.0.1", 1), "server": ("c", 80), "state": {},
        "headers": [(b"host", b"c"), (b"authorization", b"Bearer wrong"),
                    (b"content-type", b"application/json"), (b"content-length", b"100")],
    }
    asyncio.run(app(scope, receive, send))
    return got[0]["status"], asked


@pytest.fixture
def staff(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "right")
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "right")


@pytest.mark.parametrize(
    "route", ROUTES, ids=lambda r: f"{r.path}-{min(r.methods)}")
def test_a_wrong_key_is_refused_before_the_body(staff, route):
    """What counts is the act, so a route class of its own must pass this too."""
    if route.path in BODY_FIRST:
        return
    path = route.path.replace("{", "").replace("}", "")
    # The route alone, because the outer layer drops a body that nobody read.
    app = FastAPI()
    app.router.routes.append(route)
    assert _call(app, path, min(route.methods)) == (401, 0)


def test_the_routes_with_no_check_in_the_headers_are_named():
    found = {r.path for r in ROUTES
             if not any(not needs_body(d) for d in r.dependant.dependencies)}
    assert found <= BODY_FIRST


# ── The class itself ────────────────────────────────────────────────────────


def _app() -> FastAPI:
    app = FastAPI()
    app.router.route_class = KeyFirst
    return app


CALLS: list[str] = []


def _inner(x_who: Annotated[str, Header()] = "none") -> str:
    CALLS.append("inner")
    return x_who


def _check(who: Annotated[str, Depends(_inner)]) -> str:
    CALLS.append("check")
    if who == "bad":
        raise HTTPException(401, "no")
    return who


def _number(x_n: Annotated[int, Header()]) -> int:
    CALLS.append("number")
    return x_n


def _with_body(who: Annotated[str, Depends(_check)], b: int = Body()) -> str:
    return f"{who}{b}"


@pytest.fixture
def client():
    CALLS.clear()
    app = _app()

    @app.post("/one")
    def one(who: Annotated[str, Depends(_check)], a: Annotated[int, Body(embed=True)]) -> list:
        return [who, a]

    @app.post("/quiet", dependencies=[Depends(_check)])
    def quiet(a: Annotated[int, Body(embed=True)]) -> int:
        return a

    @app.post("/number")
    def number(n: Annotated[int, Depends(_number)], a: Annotated[int, Body(embed=True)]) -> int:
        return n + a

    @app.post("/mixed")
    def mixed(both: Annotated[str, Depends(_with_body)], a: int = Body()) -> list:
        return [both, a]

    return TestClient(app)


def test_the_route_gets_the_answer_of_the_check_and_it_runs_once(client):
    r = client.post("/one", json={"a": 1}, headers={"x-who": "me"})
    assert r.json() == ["me", 1]
    assert CALLS == ["inner", "check"]


@pytest.mark.parametrize("path", ["/one", "/quiet"])
def test_a_refusal_runs_once_and_comes_before_a_wrong_body(client, path):
    r = client.post(path, content="{", headers={
        "x-who": "bad", "content-type": "application/json"})
    assert (r.status_code, r.json()) == (401, {"detail": "no"})
    assert CALLS == ["inner", "check"]


def test_a_check_with_no_name_still_runs(client):
    assert client.post("/quiet", json={"a": 1}).json() == 1
    assert CALLS == ["inner", "check"]


def test_a_wrong_header_is_a_422_and_the_check_does_not_run(client):
    r = client.post("/number", json={"a": 1}, headers={"x-n": "x"})
    assert (r.status_code, r.json()["detail"][0]["loc"]) == (422, ["header", "x-n"])
    assert CALLS == []


def test_a_check_that_needs_the_body_stays_in_its_place(client):
    r = client.post("/mixed", json={"a": 1, "b": 2}, headers={"x-who": "me"})
    assert r.json() == ["me2", 1]


def test_an_override_still_replaces_the_check(client):
    client.app.dependency_overrides[_check] = lambda: "other"
    assert client.post("/one", json={"a": 1}).json() == ["other", 1]


def test_two_requests_do_not_share_an_answer(client):
    for who in ("a", "b"):
        assert client.post("/one", json={"a": 1}, headers={"x-who": who}).json() == [who, 1]


def test_two_requests_at_once_do_not_share_an_answer(client):
    """⚠️ The body of each one comes after the check of the other. One after the other,
    or with the body at once, a shared store passes this test."""
    async def go() -> list[Any]:
        checked = 0
        all_checked = asyncio.Event()

        async def one(who: str) -> Any:
            got: list[bytes] = []

            async def receive() -> dict[str, Any]:
                nonlocal checked
                checked += 1  # The body is asked for, so the check has ended.
                if checked == len(names):
                    all_checked.set()
                await asyncio.wait_for(all_checked.wait(), 20)
                return {"type": "http.request", "body": b'{"a": 1}', "more_body": False}

            async def send(message: dict[str, Any]) -> None:
                got.append(message.get("body", b""))

            await client.app({
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
                "method": "POST", "path": "/one", "raw_path": b"/one", "root_path": "",
                "scheme": "http", "query_string": b"", "client": ("1", 1), "server": ("c", 80),
                "headers": [(b"x-who", who.encode()), (b"content-type", b"application/json")],
            }, receive, send)
            return json.loads(b"".join(got))

        return await asyncio.gather(*(one(who) for who in names))

    names = [f"caller-{i}" for i in range(20)]
    assert asyncio.run(go()) == [[who, 1] for who in names]


@pytest.mark.parametrize("path", ["/one", "/quiet"])
def test_a_key_that_ends_while_a_slow_body_arrives_is_refused(client, monkeypatch, path):
    """The staff doors move money, so an old answer of the check is not enough."""
    ended = []

    def ends() -> str:
        CALLS.append("check")
        if ended:
            raise HTTPException(401, "ended")
        return "me"

    def slow():
        yield b'{"a"'
        ended.append(1)
        yield b": 1}"

    client.app.dependency_overrides[_check] = ends
    headers = {"content-type": "application/json"}
    assert client.post(path, content=slow(), headers=headers).status_code == 200
    assert CALLS == ["check"]
    ended.clear()
    CALLS.clear()
    monkeypatch.setattr(key_first, "FRESH_SECONDS", -1.0)
    r = client.post(path, content=slow(), headers=headers)
    assert (r.status_code, r.json()) == (401, {"detail": "ended"})
    assert CALLS == ["check", "check"]


def test_a_second_run_happens_once_for_all_the_checks(client, monkeypatch):
    @client.app.post("/both")
    def both(who: Annotated[str, Depends(_check)], n: Annotated[int, Depends(_number)],
             a: Annotated[int, Body(embed=True)]) -> list:
        return [who, n, a]

    clock = iter([0.0, 100.0, 100.0, 101.0])
    real = asyncio.get_running_loop

    class Loop:
        def time(self) -> float:
            return next(clock)

    monkeypatch.setattr(key_first, "asyncio", type("A", (), {
        "get_running_loop": staticmethod(lambda: real() and Loop())}))
    r = client.post("/both", json={"a": 1}, headers={"x-who": "me", "x-n": "2"})
    assert r.json() == ["me", 2, 1]
    assert CALLS.count("number") == CALLS.count("check") == 2


def test_the_walks_still_see_the_true_checks():
    app = _app()

    @app.post("/x")
    def x(who: Annotated[str, Depends(_check)], a: int = Body()) -> int:
        return a

    assert [d.call for d in app.routes[-1].dependant.dependencies] == [_check]


def test_a_check_that_would_run_twice_is_refused():
    app = _app()
    with pytest.raises(TypeError, match="again in a part that reads the body"):
        @app.post("/x")
        def x(who: Annotated[str, Depends(_check)],
              both: Annotated[str, Depends(_with_body)], a: int = Body()) -> int:
            return a


class _Object:
    def __call__(self):
        yield 1


def _yields():
    yield 1


async def _yields_later():
    yield 1


def _writes(response: Response) -> None: ...


def _later(tasks: BackgroundTasks) -> None: ...


def _hides(inner: Annotated[int, Depends(_yields)]) -> int:
    return inner


@pytest.mark.parametrize("check", [_yields, _yields_later, _writes, _later, _hides, _Object()])
def test_a_check_that_the_early_run_would_break_is_refused(check):
    app = _app()
    with pytest.raises(TypeError, match="before the body"):
        @app.post("/x", dependencies=[Depends(check)])
        def x(a: int = Body()) -> int:
            return a
