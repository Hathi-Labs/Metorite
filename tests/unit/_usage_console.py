"""A FAKE of the two usage doors of the Customer Console (USG-3, task 7036).

It holds the contract of ``project-docs/specs/operator_usage_analytics.md`` §5.3
and nothing else. The box talks to it through the real client of
``acb_auth.console_resolve``, over ``httpx.MockTransport``.
``test_the_real_console_and_the_box_agree`` runs the same box on the real app.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date, timedelta
from typing import Any, Literal
from uuid import UUID

import httpx
from acb_common.settings import get_settings
from pydantic import BaseModel, ConfigDict, Field, ValidationError

KEY = "test-deployment-key"
DAYS, FORGET = "/registry/usage/days", "/registry/usage/forget"


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class Row(_Closed):
    """§4.3. The day is on the body, and the department and the role on the person."""

    kind: Literal["module", "act"]
    key: str
    app_id: UUID | None
    count: int = Field(ge=0)
    minutes: int = Field(ge=0, le=1440)


class Person(_Closed):
    email: str
    department: None
    role: Literal["unknown"]
    rows: list[Row]


class DaysBody(_Closed):
    org_slug: str
    day: date
    people: list[Person] = Field(max_length=500)
    not_measured: bool = False


class ForgetBody(_Closed):
    org_slug: str
    emails: list[str] = Field(max_length=100)


class FakeConsole:
    def __init__(self, today: date) -> None:
        self.today = today
        #: The members of each org that is placed on this box, by Console slug.
        self.members: dict[str, set[str]] = {}
        #: ``(slug, email, day)`` to the rows that the Console holds.
        self.held: dict[tuple[str, str, date], list[dict[str, Any]]] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        #: ``(slug, day)`` of each push with no people. It is not in ``calls``.
        self.reports: list[tuple[str, str]] = []
        #: ``(slug, day)`` of each ``not_measured``. It is not in ``calls`` either.
        self.unmeasured: list[tuple[str, str]] = []
        #: The days that the Console holds as measured, by slug.
        self.measured: set[tuple[str, date]] = set()
        #: The days of which the Console knows that somebody was refused, by slug.
        self.refused: set[tuple[str, date]] = set()
        #: The status of a ``not_measured`` before the door runs, or None.
        self.unmeasured_fault: int | None = None
        #: The Console slugs whose calls get no answer.
        self.dead: set[str] = set()
        #: Runs after a forget is done and before the answer.
        self.during_forget: Callable[[], None] = lambda: None
        #: Answers a status or raises before the door runs, by path.
        self.fault: Callable[[str], int | None] = lambda _path: None
        #: Runs after the rows of a push arrive and before the answer.
        self.during: Callable[[], Awaitable[None]] | None = None
        #: True for a push that the door refuses, with :attr:`refusal`.
        self.refusal = 422
        self.refuse: Callable[[dict[str, Any]], bool] = lambda _body: False
        #: Not None: a push arrives and hangs, and :meth:`finish` commits it late.
        self.hung: list[httpx.Request] | None = None

    def paths(self) -> list[str]:
        return [path for path, _body in self.calls]

    def sent(self) -> list[tuple[str, date, int]]:
        """``(address, day, rows)`` of each person of each push, in order."""
        return [(p["email"], date.fromisoformat(b["day"]), len(p["rows"]))
                for path, b in self.calls if path == DAYS for p in b["people"]]

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.headers["authorization"] == f"Bearer {KEY}"
        path, raw = request.url.path, json.loads(request.content)
        if raw.get("not_measured"):
            self.unmeasured.append((raw["org_slug"], raw["day"]))
        elif path == DAYS and not raw["people"]:
            self.reports.append((raw["org_slug"], raw["day"]))
        else:
            self.calls.append((path, raw))
        if raw["org_slug"] in self.dead:
            raise httpx.ConnectTimeout("no answer")
        status = self.fault(path)
        if status is None and raw.get("not_measured"):
            status = self.unmeasured_fault
        if status is None and path == DAYS and raw["people"] and self.refuse(raw):
            status = self.refusal
        if status is not None:
            return httpx.Response(status, json={"detail": f"refused {raw}"})
        try:
            body = {DAYS: DaysBody, FORGET: ForgetBody}[path].model_validate(raw)
        except ValidationError:
            return httpx.Response(422, json={"detail": "refused"})
        if body.org_slug not in self.members:
            return httpx.Response(404, json={"detail": "not found"})
        if isinstance(body, ForgetBody):
            for key in [k for k in self.held if k[0] == body.org_slug and k[1] in body.emails]:
                del self.held[key]
            self.during_forget()
            return httpx.Response(200, json={"forgotten": True})
        return self._take(body)

    def _take(self, body: DaysBody) -> httpx.Response:
        if not self.today - timedelta(days=35) <= body.day <= self.today:
            return httpx.Response(422, json={"detail": "refused"})
        if body.not_measured:
            if body.people:
                return httpx.Response(422, json={"detail": "refused"})
            self.refused.add((body.org_slug, body.day))
            self._no_false_0()
            return httpx.Response(200, json={"dropped": []})
        self.measured.add((body.org_slug, body.day))
        dropped = []
        for at, person in enumerate(body.people):
            assert re.fullmatch(r"[^\sA-Z]+@[^\sA-Z]+", person.email)
            if person.email not in self.members[body.org_slug]:
                dropped.append(at)
                continue
            place = (body.org_slug, person.email, body.day)
            self.held.pop(place, None)
            if person.rows:
                self.held[place] = [r.model_dump(mode="json") for r in person.rows]
        self._no_false_0()
        return httpx.Response(200, json={"dropped": dropped})

    def _no_false_0(self) -> None:
        self.measured -= self.refused - {(k[0], k[2]) for k in self.held}

    async def answer(self, request: httpx.Request) -> httpx.Response:
        push = request.url.path == DAYS and bool(json.loads(request.content)["people"])
        hangs = push and self.hung is not None
        if hangs:
            self.hung.append(request)
        else:
            out = self.handle(request)
        if self.during is not None and push:
            await self.during()
        if hangs:
            await asyncio.Event().wait()
        return out

    def finish(self) -> None:
        """The Console commits each push that hung, after the box gave up."""
        requests, self.hung = self.hung or [], None
        for request in requests:
            assert self.handle(request).status_code == 200

    def wire(self, monkeypatch: Any) -> FakeConsole:
        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.invalid")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", KEY)
        monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
        get_settings.cache_clear()
        monkeypatch.setattr(
            "acb_auth.console_resolve._new_http_client",
            lambda *a, **k: httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))
        return self


@contextlib.asynccontextmanager
async def drip(monkeypatch: Any) -> AsyncIterator[None]:
    """A real TCP server that sends one byte of its answer each 0.05 s. The box
    calls it with the real HTTP client."""
    async def serve(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(ConnectionError):
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
            while not writer.is_closing():
                writer.write(b" ")
                await writer.drain()
                await asyncio.sleep(0.05)

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", f"http://127.0.0.1:{port}")
    get_settings.cache_clear()
    monkeypatch.setattr("acb_auth.console_resolve._new_http_client",
                        lambda timeout=10.0: httpx.AsyncClient(timeout=timeout, trust_env=False))
    try:
        yield
    finally:
        server.close()
