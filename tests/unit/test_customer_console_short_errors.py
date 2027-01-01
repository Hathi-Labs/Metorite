"""Task 7070: a 422 of the Customer Console is short, on each route.

The failure modes:

  1. **One body with very many wrong items** makes FastAPI build one error for each
     item, and that holds the event loop.
  2. **A small error repeats a large input**, such as the object around a missing field.
  3. **A new route, or an upgrade of FastAPI, escapes the limit.** The walk finds it.
"""
from __future__ import annotations

import asyncio
import copy
import json
from typing import Annotated, Any

import pytest

pytest.importorskip("fastapi")
from customer_console import auth, short_errors
from customer_console import main as console
from customer_console.short_errors import MOST_ERRORS, MOST_TEXT
from fastapi import Body, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from pydantic import BaseModel

#: These make their own 422. The three sign-in classes read 16 KB at most, and
#: `QuietRoute` gives FastAPI no body.
OWN = {"_PasskeySigninRoute", "_PasskeyAnswerRoute", "_PasskeyStaffRoute", "QuietRoute"}
ROUTES = [r for r in console.app.routes if isinstance(r, APIRoute)]


def _fields(dependant) -> list[Any]:
    return [*dependant.body_params, *(f for d in dependant.dependencies for f in _fields(d))]


@pytest.mark.parametrize("route", ROUTES, ids=lambda r: f"{r.path}-{min(r.methods)}")
def test_each_route_bounds_its_errors(route):
    if type(route).__name__ in OWN:
        if type(route).__name__ == "QuietRoute":
            assert _fields(route.dependant) == [], "FastAPI would build each error"
        else:
            assert route.body_bytes <= 16_384
        return
    assert isinstance(route, short_errors.ShortErrors)
    for field in _fields(route.dependant):
        assert isinstance(field._type_adapter, short_errors._Bounded)


def test_the_walk_sees_each_route():
    """A route of ``include_router`` is another type, and the walk would miss it."""
    from fastapi.routing import APIRoute as Api
    from starlette.routing import Route

    assert {type(r) for r in console.app.routes if not isinstance(r, (Api, Route))} == set()


def test_a_copy_of_the_adapter_works():
    field = next(f for r in ROUTES for f in _fields(r.dependant)
                 if isinstance(f._type_adapter, short_errors._Bounded))
    assert isinstance(copy.copy(field._type_adapter), short_errors._Bounded)


class _Model(BaseModel):
    model_config = {"extra": "forbid"}

    name: str
    items: list[int] = []
    table: dict[str, int] = {}


def _part(inner: _Model, more: int = Body()) -> int:
    return more


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.router.route_class = short_errors.ShortErrors
    app.add_exception_handler(RequestValidationError, short_errors.answer)

    @app.post("/one")
    def one(body: _Model) -> dict[str, Any]:
        return body.model_dump()

    @app.post("/part")
    def in_a_part(more: Annotated[int, Depends(_part)]) -> int:
        return more

    @app.post("/two")
    def two(body: _Model, other: int = Body()) -> int:
        return other

    return TestClient(app)


def _wrong(kind: str, n: int) -> dict[str, Any]:
    many = {f"k{i}": "x" for i in range(n)}
    return {"name": "a", **{
        "list": {"items": ["x"] * n}, "dictionary": {"table": many}, "unknown keys": many}[kind]}


@pytest.mark.parametrize("kind", ["list", "dictionary", "unknown keys"])
class TestManyErrors:
    def test_above_the_limit_there_is_one_error(self, client, kind):
        r = client.post("/one", json=_wrong(kind, 100 * MOST_ERRORS))
        assert r.status_code == 422
        assert r.json()["detail"] == [{
            "type": "too_many_errors", "loc": ["body"], "input": None,
            "msg": f"The body has more than {MOST_ERRORS} errors", "ctx": {"most": MOST_ERRORS}}]

    def test_two_bodies_in_one_have_the_limit_too(self, client, kind):
        r = client.post("/two", json={"body": _wrong(kind, 100 * MOST_ERRORS), "other": 1})
        assert [(e["type"], e["loc"]) for e in r.json()["detail"]] == [
            ("too_many_errors", ["body", "body"])]

    def test_a_body_of_a_dependency_has_the_limit_too(self, client, kind):
        r = client.post("/part", json={"inner": _wrong(kind, 100 * MOST_ERRORS), "more": 1})
        assert [(e["type"], e["loc"]) for e in r.json()["detail"]] == [
            ("too_many_errors", ["body", "inner"])]

    def test_up_to_the_limit_each_error_is_there(self, client, kind):
        detail = client.post("/one", json=_wrong(kind, MOST_ERRORS)).json()["detail"]
        assert len(detail) == MOST_ERRORS
        assert all(e["msg"] and e["input"] == "x" for e in detail)

    def test_fastapi_builds_no_error_above_the_limit(self, client, kind):
        """The time is in this step, so the count here is the proof."""
        route = next(r for r in client.app.routes if getattr(r, "path", "") == "/one")
        _, errors = route.dependant.body_params[0].validate(
            _wrong(kind, 100 * MOST_ERRORS), loc=("body",))
        assert len(errors) == 1


class TestLargeInputs:
    def test_a_missing_field_does_not_repeat_the_body(self, client):
        r = client.post("/one", json={"items": [1] * 100_000})
        assert [(e["type"], e["loc"]) for e in r.json()["detail"]] == [("missing", ["body", "name"])]
        assert len(r.content) < 1000

    def test_a_long_text_and_a_long_key_are_cut(self, client):
        long = "x" * 100_000
        r = client.post("/one", json={"name": "a", "items": long, long: 1})
        assert {len(e["loc"][-1]) for e in r.json()["detail"]} == {len("items"), MOST_TEXT}
        assert len(r.content) < 2000

    @pytest.mark.parametrize("raw", [
        "नमस्ते ".encode() * 50, b"x" + "é".encode() * 200, b"\xff\xfe\x00"])
    def test_a_body_that_is_not_json_gives_a_422(self, client, raw):
        """The cut can be inside a character, and the answer was then a 500."""
        r = client.post("/one", content=raw, headers={"content-type": "text/plain"})
        assert (r.status_code, len(r.json()["detail"])) == (422, 1)

    @pytest.mark.parametrize("value", ["NaN", "-Infinity", '"\\ud800"', '["\\ud800"]'])
    def test_a_value_with_no_json_form_gives_a_422(self, client, value):
        r = client.post("/one", content='{"name": "a", "items": [' + value + "]}",
                        headers={"content-type": "application/json"})
        assert r.status_code == 422

    def test_an_error_of_a_route_itself_gets_no_new_field(self):
        """The usage doors send the kind and the place only."""
        own = {"type": "too_long", "loc": ("body",)}
        assert short_errors._short(own) == own

    def test_a_very_large_number_does_not_come_back(self, client):
        r = client.post("/one", content='{"name": 1' + "0" * 4000 + "}",
                        headers={"content-type": "application/json"})
        assert (r.status_code, len(r.content) < 1000) == (422, True)

    def test_the_answer_itself_lists_at_most_the_limit(self):
        """Each field of a body has the limit alone, so many fields can pass it."""
        errors = [{"type": "x", "loc": ("body",), "msg": "m"}] * (3 * MOST_ERRORS)
        r = asyncio.run(short_errors.answer(None, RequestValidationError(errors)))
        assert len(json.loads(r.body)["detail"]) == MOST_ERRORS

    def test_a_message_that_quotes_the_value_is_cut(self):
        kept = short_errors._short({"type": "x", "loc": ("body",), "msg": "a" * 100_000,
                                    "ctx": {"value": "b" * 100_000}})
        assert (len(kept["msg"]), len(kept["ctx"]["value"])) == (
            short_errors.MOST_MESSAGE, MOST_TEXT)

    def test_a_correct_body_still_passes(self, client):
        r = client.post("/one", json={"name": "a", "items": [1]})
        assert r.json() == {"name": "a", "items": [1], "table": {}}


@pytest.mark.parametrize(("path", "body"), [
    ("/v1/chat/completions", {"model": "m", "messages": [1] * 1000}),
    ("/v1/embeddings", {"model": "m", "input": [1] * 1000}),
    ("/v1/decide", {"tier": "t", "state": "s", "questions": {str(i): 1 for i in range(1000)}}),
])
def test_the_large_routes_answer_with_few_errors(monkeypatch, path, body):
    """After the sign-in check, on the app itself."""
    monkeypatch.setitem(
        console.app.dependency_overrides, auth.organization_from_key_or_deployment, lambda: None)
    r = TestClient(console.app).post(path, json=body)
    assert r.status_code == 422
    assert 1 <= len(r.json()["detail"]) <= 2
    assert len(r.content) < 1000


@pytest.mark.parametrize(("path", "body", "field"), [
    ("/v1/chat/completions", {"model": "m", "messages": [1, 2, 3]}, ["body", "messages"]),
    ("/v1/embeddings", {"model": "m", "input": [1, 2, 3]}, ["body", "input", "list[str]"]),
])
def test_the_first_wrong_item_ends_the_check(monkeypatch, path, body, field):
    """So a list of two million wrong items builds one error and not two million."""
    monkeypatch.setitem(
        console.app.dependency_overrides, auth.organization_from_key_or_deployment, lambda: None)
    detail = TestClient(console.app).post(path, json=body).json()["detail"]
    items = [e["loc"] for e in detail if isinstance(e["loc"][-1], int)]
    assert items == [[*field, 0]]
