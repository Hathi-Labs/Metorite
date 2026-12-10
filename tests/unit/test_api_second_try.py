"""A busy API: the platform waits, tries again and then says so (task 6024).

Spec: ``project-docs/specs/api_connections.md`` §2.4a. Production, 2026-12-09:
four ``api_read`` calls met a 429 of Zoho Books. The model read "The API
answered with an error (status 429). Say so, and do not guess its data." It
tried again at once, and then it gave up. The ``mcp.call`` line said ``ok``.

Only the row store, Redis, the wire and the wait are fakes
(``_api_call_fakes``). No request leaves the box, and no test sleeps.

| # | Mutation | Test that fails |
|---|---|---|
| ST1 | ``fetch`` drops the second try | ``test_a_429_that_clears_gives_the_model_the_data`` |
| ST2 | the wait ignores ``Retry-After`` | ``test_the_wait_follows_retry_after`` |
| ST3 | a wait past the cap still runs | ``test_a_wait_past_the_cap_gets_no_second_try`` |
| ST4 | a daily limit waits | ``test_a_daily_limit_gets_no_second_try`` |
| ST5 | the second try ignores the class or the method | ``test_a_write_never_gets_a_second_try`` |
| ST6 | a walk waits for each page | ``test_a_walk_waits_one_time`` |
| ST7 | the HTTP route waits | ``test_the_http_route_answers_at_once`` |
| ST8 | the gate logs ``ok`` for a refused call | ``test_the_log_line_holds_the_true_outcome`` |
| ST9 | the wait runs inside a database session | ``test_no_database_session_is_open_during_the_wait`` |
"""
from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from acb_common import bind_run_context, clear_run_context, get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant
from acb_common.tool_refusals import is_refusal
from acb_skills import progress_notice, server_brief
from gateway import outbound_guard
from gateway.connections import api_egress
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.routes import api_connections as routes
from orchestrator import executor

from tests.unit import _api_call_fakes as f
from tests.unit._maf_mcp_fakes import native_agent
from tests.unit.test_api_chat_tools import _attach, _call, _chat_flag

READ = "/connections/api/zoho_books/read"
SECRET_WORDS = "For security reasons your organization has been blocked"


# ── Fixtures and helpers ────────────────────────────────────────────────────


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """The chat of the admin of org A, with one Zoho Books connection."""
    clear_tenant()
    clear_run_context()
    server_brief.set_attached([], [])
    server_brief.set_api_attached([], [])
    rows, wire, raw = f.hermetic(monkeypatch)
    waits = f.no_waits(monkeypatch)
    _chat_flag(monkeypatch)
    token = bind_tenant(f.ORG_A)
    bind_run_context(user=f.ADMIN, member_verified=True)
    try:
        yield SimpleNamespace(rows=rows, wire=wire, redis=raw, waits=waits)
    finally:
        clear_run_context()
        release_tenant(token)
        server_brief.set_attached([], [])
        server_brief.set_api_attached([], [])


def _limit(code: int = 44, status: int = 429, *, after: str | None = None) -> Any:
    """A "not now" answer of Zoho Books, as its public documents show it."""
    return outbound_guard.Answer(
        status_code=status, body=json.dumps({"code": code, "message": SECRET_WORDS}).encode(),
        headers=httpx.Headers({"Retry-After": after} if after is not None else {}))


def _ok(count: int = 1) -> Any:
    return outbound_guard.Answer(status_code=200, body=f.books_page(count))


async def _read(**arguments: Any) -> tuple[str, dict[str, Any]]:
    """One ``api_read`` through the gate. Returns the text and its line."""
    agent = await _attach(native_agent())
    arguments.setdefault("connection", "zoho_books")
    arguments.setdefault("op", "list_invoices")
    arguments.setdefault("args", {})
    with structlog.testing.capture_logs() as logs:
        done = await _call(agent, "api_read", **arguments)
    (line,) = [e for e in logs if e["event"] == "mcp.call"]
    return str(done.result), line


# ── 1. The platform waits and tries again ───────────────────────────────────


@pytest.mark.parametrize("first", [_limit(44), _limit(1070), _limit(43), _limit(0, 503)],
                         ids=["per-minute", "at-the-same-time", "not-documented", "503"])
async def test_a_429_that_clears_gives_the_model_the_data(world, first) -> None:
    world.wire.answer = [first, _ok()]
    text, line = await _read()
    assert "invoice_id" in text and "Refused" not in text, text
    assert len(world.wire.sent) == 2
    assert world.waits == [api_egress.BUSY_WAIT_S]
    assert line["outcome"] == "ok" and "failure" not in line


async def test_a_429_that_does_not_clear_says_what_to_do(world) -> None:
    world.wire.answer = [_limit(), _limit()]
    text, line = await _read()
    assert len(world.wire.sent) == 2, "a third request went out"
    assert is_refusal(text)
    assert "Zoho Books is busy" in text
    assert "tried 2 times over 15 seconds" in text
    assert "Answer with each part that you have" in text
    assert "write again in a few minutes" in text
    assert SECRET_WORDS not in text
    assert (line["outcome"], line["failure"], line["status"]) == ("error", "busy", 429)


async def test_the_wait_follows_retry_after(world) -> None:
    world.wire.answer = [_limit(after="7"), _ok()]
    text, _line = await _read()
    assert "invoice_id" in text
    assert world.waits == [7.0]


@pytest.mark.parametrize(("after", "words"), [
    ("21", "about 1 minute"), ("300", "about 5 minutes"), ("86400", "about 24 hours")])
async def test_a_wait_past_the_cap_gets_no_second_try(world, after, words) -> None:
    """The first request, the wait and the second request fit 30 seconds, and
    the second request may take 10. So 20 seconds is the longest wait."""
    world.wire.answer = [_limit(after=after), _ok()]
    text, line = await _read()
    assert len(world.wire.sent) == 1 and world.waits == []
    assert f"asked for a wait of {words}" in text
    assert f"write again in {words}" in text
    assert line["outcome"] == "error"


async def test_the_longest_wait_fits_the_cap(world) -> None:
    world.wire.answer = [_limit(after="20"), _ok()]
    text, _line = await _read()
    assert world.waits == [20.0] and "invoice_id" in text
    assert api_egress.READ_TOTAL_S == 30.0 and api_egress.READ_TRIES == 2


@pytest.mark.parametrize("after", [None, "5"])
async def test_a_daily_limit_gets_no_second_try(world, after) -> None:
    """Zoho Books names its limit of the day with the code 45."""
    world.wire.answer = [_limit(45, after=after), _ok()]
    text, line = await _read()
    assert len(world.wire.sent) == 1 and world.waits == []
    assert "tomorrow" in text and "smaller part" in text
    assert "second" not in text and "minute" not in text, text
    assert (line["outcome"], line["failure"], line["status"]) == ("error", "daily_limit", 429)


async def test_the_code_45_of_another_api_is_not_a_daily_limit() -> None:
    """The closed list of codes belongs to one template."""
    from gateway.connections.api import call

    body = json.dumps({"code": 45}).encode()
    assert call.limit_kind("zoho_books", body) == call.LIMIT_DAILY
    assert call.limit_kind("zoho_books", b'{"code": "45"}') == call.LIMIT_DAILY
    for other in (call.limit_kind("salesforce", body), call.limit_kind("zoho_books", b"<html>"),
                  call.limit_kind("zoho_books", b'{"code": 44}'),
                  call.limit_kind("zoho_books", b'{"code": true}'),
                  call.limit_kind("zoho_books", b"[45]")):
        assert other == call.LIMIT_BUSY


@pytest.mark.parametrize("fault", [
    httpx.ReadTimeout("late"), outbound_guard.OutboundRefused("www.zohoapis.in", "timeout")],
    ids=["httpx", "guard"])
async def test_a_read_that_timed_out_runs_one_more_time(world, fault) -> None:
    world.wire.answer = [fault, _ok()]
    text, line = await _read()
    assert "invoice_id" in text and len(world.wire.sent) == 2
    assert world.waits == [], "a timeout waited before the second try"
    assert line["outcome"] == "ok"
    world.wire.answer = [fault, fault]
    text, line = await _read()
    assert "Zoho Books did not answer" in text and "tried 2 times" in text
    assert (line["outcome"], line["failure"]) == ("timeout", "timed_out")


@pytest.mark.parametrize(("status", "words", "kind"), [
    (401, "needs an admin to connect it again (status 401)", "needs_sign_in"),
    (403, "does not let this connection do that (status 403)", "not_allowed"),
    (400, "If an argument is wrong, fix it", "refused"),
    (500, "answered with an error (status 500)", "refused"),
    (413, "is too large", "too_large"),
])
async def test_each_other_error_gets_one_try(world, status, words, kind) -> None:
    world.wire.answer = [_limit(57, status), _ok()]
    text, line = await _read()
    assert len(world.wire.sent) == 1 and world.waits == []
    assert words in text and is_refusal(text) and SECRET_WORDS not in text
    assert (line["outcome"], line["failure"], line["status"]) == ("error", kind, status)


async def test_an_answer_over_the_cap_is_too_large(world) -> None:
    world.wire.answer = [outbound_guard.Answer(status_code=200, body=b"{", cut=True), _ok()]
    text, line = await _read()
    assert "too large" in text and "with per_page" in text
    assert len(world.wire.sent) == 1
    assert (line["outcome"], line["failure"]) == ("error", "too_large")


# ── 2. The limits of the second try ─────────────────────────────────────────


@pytest.mark.parametrize(("cls", "method"), [("B", "GET"), ("C", "GET"), ("A", "POST")])
async def test_a_write_never_gets_a_second_try(monkeypatch, cls, method) -> None:
    """The rule sits in the seam, so a later write route cannot inherit the
    second try."""
    _, wire, _ = f.hermetic(monkeypatch)
    waits = f.no_waits(monkeypatch)
    wire.answer = [_limit(), _ok()]
    found = await routes._resolve(f.user(), "zoho_books")
    op = replace(ZOHO_BOOKS.op("list_invoices"), cls=cls, method=method)
    ready = replace(await api_egress.ready(found.org, found.template, found.row,
                                           ZOHO_BOOKS.op("list_invoices")), op=op)

    async def _tell(_seconds: float) -> None:
        raise AssertionError("the write waited")

    with pytest.raises(api_egress.Refused) as caught:
        await api_egress.fetch(ready, {}, api_egress.Record(),
                               patience=api_egress.Patience(on_wait=_tell))
    assert caught.value.extra["status"] == 429
    assert len(wire.sent) == 1 and waits == []


async def test_the_http_route_answers_at_once(monkeypatch) -> None:
    """The route has no member who reads a progress line, so it waits never.
    The detail holds closed words and numbers of the limit."""
    _, wire, _ = f.hermetic(monkeypatch)
    waits = f.no_waits(monkeypatch)
    wire.answer = [_limit(after="7"), _ok()]
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 502 and len(wire.sent) == 1 and waits == []
    detail = r.json()["detail"]
    assert (detail["code"], detail["status"], detail["limit"], detail["wait_s"]) == (
        "upstream_error", 429, "busy", 7)


async def test_a_walk_waits_one_time(world) -> None:
    """One call of the tool waits one time. The walk then goes on, and the
    next 429 stops it, as before."""
    size = ZOHO_BOOKS.op("list_invoices").paging.size
    world.wire.answer = [_ok(size), _limit(), _ok(3)]
    text, line = await _read(total=True)
    assert '"records": 203' in text or '"pages_read": 2' in text, text
    assert world.waits == [api_egress.BUSY_WAIT_S] and len(world.wire.sent) == 3
    assert line["outcome"] == "ok"
    world.waits.clear()
    world.wire.answer = [_ok(size), _limit(), _ok(size), _limit()]
    text, _line = await _read(total=True)
    assert len(world.waits) == 1 and routes.PROVIDER_LIMIT in text, text


async def test_a_wait_never_passes_the_end_of_a_walk(world) -> None:
    """The tool limit leaves a walk some seconds. A wait that would pass them
    does not start."""
    _seconds = api_egress._monotonic()
    late = api_egress.Patience(on_wait=lambda _s: None, ends_at=_seconds + 15.0)
    refused = api_egress.Refused(502, "upstream_error", status=429, limit="busy")
    op = ZOHO_BOOKS.op("list_invoices")
    assert api_egress._wait_for(refused, op, late, 1.0) is None
    late.ends_at = _seconds + 26.0
    assert api_egress._wait_for(refused, op, late, 1.0) == api_egress.BUSY_WAIT_S


def test_several_reads_do_not_try_again_at_the_same_moment() -> None:
    """The chat sends several reads at the same time. The stagger spreads the
    second tries, and the wait never passes the cap."""
    op = ZOHO_BOOKS.op("list_invoices")

    def _waits(wait_s: int) -> set[float]:
        refused = api_egress.Refused(502, "upstream_error", status=429, limit="busy",
                                     wait_s=wait_s)
        return {api_egress._wait_for(refused, op, api_egress.Patience(on_wait=lambda _s: None),
                                     0.0) for _ in range(20)}

    spread = _waits(5)
    assert len(spread) > 1
    assert all(5.0 <= w <= 5.0 + api_egress.STAGGER_S for w in spread), spread
    assert all(19.0 <= w <= 20.0 for w in _waits(19)), "a stagger passed the cap"


async def test_the_second_try_spends_one_more_call_of_our_own_limits(world) -> None:
    world.wire.answer = [_limit(), _ok()]
    await _read()
    counts = [v for k, v in world.redis.data.items()
              if ("api-budget" in k or "api-call" in k) and isinstance(v, int)]
    assert len(counts) >= 4 and set(counts) == {2}, world.redis.data


async def test_our_own_limit_stops_the_second_try(world, monkeypatch) -> None:
    """Mutation: drop ``may_spend``, and a second request goes."""
    monkeypatch.setattr(api_egress, "API_MEMBER_CALLS_PER_MINUTE", 1)
    world.wire.answer = [_limit(), _ok()]
    text, line = await _read()
    assert len(world.wire.sent) == 1 and world.waits == []
    assert "Zoho Books is busy" in text and "tried one time" in text
    assert (line["outcome"], line["status"]) == ("error", 429)


@pytest.mark.parametrize(("status", "body", "kind"), [
    (403, b'[{"errorCode":"REQUEST_LIMIT_EXCEEDED","message":"x"}]', "daily_limit"),
    (403, b'[{"errorCode":"INSUFFICIENT_ACCESS","message":"x"}]', "not_allowed"),
])
def test_the_daily_limit_of_salesforce_is_a_403(status, body, kind) -> None:
    from fastapi import HTTPException
    from orchestrator import api_tools

    answer = outbound_guard.Answer(status_code=status, body=body)
    extra = api_egress._limit_of(SimpleNamespace(id="salesforce"), answer)
    failure = api_tools.failure_of(HTTPException(502, {
        "code": "upstream_error", "status": status, **extra}))
    assert failure is not None and failure.kind == kind
    assert api_egress._limit_of(SimpleNamespace(id="zoho_books"), answer) == {}


async def test_no_database_session_is_open_during_the_wait(world, monkeypatch) -> None:
    from contextlib import asynccontextmanager

    open_now: list[int] = [0]
    seen: list[int] = []

    @asynccontextmanager
    async def _session(_org: str) -> Any:
        open_now[0] += 1
        try:
            yield object()
        finally:
            open_now[0] -= 1

    monkeypatch.setattr(routes, "tenant_session", _session)

    async def _sleep(_seconds: float) -> None:
        seen.append(open_now[0])

    monkeypatch.setattr(api_egress, "_sleep", _sleep)
    world.wire.answer = [_limit(), _ok()]
    await _read()
    assert seen == [0]


# ── 3. The member hears about the wait ──────────────────────────────────────


async def test_the_member_hears_about_the_wait(world, monkeypatch) -> None:
    import asyncio

    monkeypatch.setattr(get_settings(), "chat_progress_notice_orgs", "*", raising=False)
    queue: asyncio.Queue[Any] = asyncio.Queue()
    monkeypatch.setattr(progress_notice, "_run_queue", lambda: queue)
    world.wire.answer = [_limit(after="12"), _ok()]
    await _read()
    events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert [e["value"]["text"] for e in events if e["name"] == progress_notice.EVENT] == [
        "Zoho Books is busy. I wait 12 seconds and try again."]
    assert executor is not None


async def test_a_fault_of_the_line_never_fails_the_read(world, monkeypatch) -> None:
    async def _boom(_text: str) -> bool:
        raise RuntimeError("no queue")

    monkeypatch.setattr(progress_notice, "emit_progress", _boom)
    world.wire.answer = [_limit(), _ok()]
    text, _line = await _read()
    assert "invoice_id" in text


# ── 4. Our own limits, and the log line ─────────────────────────────────────


async def test_our_own_daily_budget_is_a_daily_limit(world, monkeypatch) -> None:
    """Before, the text said "Wait 40000 seconds, then try once more". The
    budget opens at 00:00 UTC."""
    from datetime import UTC, datetime

    monkeypatch.setattr(routes, "_utcnow", lambda: datetime(2026, 12, 10, 18, 30, tzinfo=UTC))
    agent_budget = api_egress.member_budget(ZOHO_BOOKS)
    await _read()
    for key in [k for k in world.redis.data if "api-budget" in k]:
        world.redis.data[key] = agent_budget
    sent = len(world.wire.sent)
    text, line = await _read()
    assert len(world.wire.sent) == sent, "the call passed the budget"
    assert "that Metorite allows for today are used up" in text
    assert "opens again in about 6 hours" in text and "tomorrow" not in text, text
    assert "second" not in text and "minute" not in text, text
    assert (line["outcome"], line["failure"], line["status"]) == ("refused", "daily_limit", 429)


@pytest.mark.parametrize(("answer", "outcome"), [
    (_limit(), "error"), (_limit(57, 500), "error"), (httpx.ReadTimeout("late"), "timeout"),
    (httpx.ConnectError("no"), "timeout"),
], ids=["429", "500", "timeout", "connect"])
async def test_the_log_line_holds_the_true_outcome(world, answer, outcome) -> None:
    """Production, 2026-12-09: ``mcp.call outcome=ok`` for a refused read."""
    world.wire.answer = lambda _sent: answer
    _text, line = await _read()
    assert (line["kind"], line["server"], line["outcome"]) == ("api", "zoho_books", outcome)


async def test_a_call_that_sent_no_request_logs_refused(world) -> None:
    for arguments in ({"op": "list_invoices", "args": {"planet": "x"}},
                      {"op": "list_invoices", "file": True}):
        _text, line = await _read(**arguments)
        assert line["outcome"] == "refused", (arguments, line)
    assert world.wire.sent == []
