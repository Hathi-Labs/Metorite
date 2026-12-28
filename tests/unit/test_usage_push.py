"""USG-3 (task 7036): the client of the usage doors, the slug and the flag.

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.3. The box logic is in
``test_usage_push_r8.py``, on a real database.
"""
from __future__ import annotations

import asyncio
import time
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from acb_auth import console_resolve
from acb_auth.org_aliases import console_slug_of
from acb_common.settings import get_settings
from gateway import usage_push
from gateway.jobs import worker

from tests.unit._usage_console import FORGET, FakeConsole, drip

TODAY = date(2026, 12, 28)
ORG = "3f0c1a52-7f1e-4a53-9b1e-5d2c6a7b8c90"
OTHER = "a1b2c3d4-0000-4000-8000-00000000000b"
ANA = "ana@usg.test"
ROW = {"kind": "module", "key": "crm", "app_id": None, "count": 1, "minutes": 2}


@pytest.fixture
def console(monkeypatch):
    fake = FakeConsole(TODAY).wire(monkeypatch)
    fake.members["acme"] = {ANA}
    yield fake
    get_settings.cache_clear()


def _people(*emails: str) -> list[dict]:
    return [{"email": e, "department": None, "role": "unknown", "rows": [ROW]} for e in emails]


async def _push(*emails: str, slug: str = "acme") -> list[int]:
    return await console_resolve.push_usage_days_on_console(
        org_slug=slug, day=TODAY, people=_people(*emails))


# ── The slug of the Console ─────────────────────────────────────────────────


@pytest.mark.parametrize(("aliases", "own", "slug"), [
    ("", "acme", "acme"),
    (f"dewin={ORG}", "default", "dewin"),
    (f"dewin={OTHER}", "acme", "acme"),
    (f"dewin={OTHER}", "dewin", None),              # Its own slug names another org there.
    (f"dewin={ORG},second={ORG}", "default", None),  # Two names: never guess.
    ("", "", None),
])
def test_the_console_slug_of_an_org(monkeypatch, aliases, own, slug) -> None:
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", aliases)
    assert console_slug_of(ORG.upper(), own) == slug


# ── The client ──────────────────────────────────────────────────────────────


async def test_a_push_answers_the_dropped_positions(console) -> None:
    assert await _push("gone@usg.test", ANA) == [0]
    assert list(console.held) == [("acme", ANA, TODAY)]


@pytest.mark.parametrize("status", [401, 403, 404, 422, 429, 500, 503])
async def test_each_other_status_is_a_failure_with_no_text_of_the_answer(console, status) -> None:
    console.fault = lambda _path: status  # The fake echoes the body in this answer.
    for call in (_push(ANA), console_resolve.forget_usage_on_console(
            org_slug="acme", emails=[ANA])):
        with pytest.raises(console_resolve.ConsoleUsageUnavailable) as caught:
            await call
        assert str(caught.value) == f"HTTP {status}"


async def test_an_org_that_is_not_placed_here_is_a_failure(console) -> None:
    with pytest.raises(console_resolve.ConsoleUsageUnavailable, match="HTTP 404"):
        await _push(ANA, slug="another")


async def test_a_transport_error_keeps_its_class_only(console) -> None:
    def broken(_path: str) -> None:
        raise httpx.ConnectTimeout(f"no answer for {ANA}")

    console.fault = broken
    with pytest.raises(console_resolve.ConsoleUsageUnavailable) as caught:
        await _push(ANA)
    assert str(caught.value) == "ConnectTimeout"
    assert caught.value.__suppress_context__


@pytest.mark.parametrize("answer", [
    {}, {"dropped": None}, {"dropped": ["ana"]}, {"dropped": [1]}, {"dropped": [-1]},
    {"dropped": [True]}, [], {"dropped": [ANA]},
])
async def test_a_200_with_no_legal_positions_is_a_failure(monkeypatch, console, answer) -> None:
    monkeypatch.setattr(console, "handle", lambda _r: httpx.Response(200, json=answer))
    console.wire(monkeypatch)
    with pytest.raises(console_resolve.ConsoleUsageUnavailable, match="no legal positions"):
        await _push(ANA)


@pytest.mark.parametrize("answer", [
    {"json": {}}, {"html": "<html>ok</html>"}, {"json": []}, {"json": {"forgotten": False}},
    {"json": {"forgotten": 1}}, {"json": {"forgotten": "true"}},
    {"json": {"forgotten": True, "left": 2}},
])
async def test_only_the_exact_answer_says_that_a_person_is_forgotten(
    monkeypatch, console, answer,
) -> None:
    monkeypatch.setattr(console, "handle", lambda _r: httpx.Response(200, **answer))
    console.wire(monkeypatch)
    with pytest.raises(console_resolve.ConsoleUsageUnavailable, match="does not say forgotten"):
        await console_resolve.forget_usage_on_console(org_slug="acme", emails=[ANA])


async def test_the_exact_answer_of_the_forget_is_taken(console) -> None:
    await console_resolve.forget_usage_on_console(org_slug="acme", emails=[ANA])
    assert console.paths() == [FORGET]


async def test_the_client_tells_a_refusal_and_no_answer_apart(console) -> None:
    async def kind_of(fault) -> type:
        console.fault = fault
        with pytest.raises(console_resolve.ConsoleUsageUnavailable) as caught:
            await _push(ANA)
        return caught.type

    def broken(_path: str) -> None:
        raise httpx.ReadError("gone")

    assert await kind_of(lambda _p: 422) is console_resolve.ConsoleUsageRefused
    assert await kind_of(broken) is console_resolve.ConsoleUsageNoAnswer
    for status in (404, 503):
        assert await kind_of(
            lambda _p, s=status: s) is console_resolve.ConsoleUsageUnavailable


async def test_a_console_that_drips_bytes_ends_at_the_limit(monkeypatch, console) -> None:
    """httpx limits each read, and a byte arrives before each limit. So only a
    limit on the whole call ends it. The server is a real one."""
    async with drip(monkeypatch):
        monkeypatch.setattr(console_resolve, "_USAGE_TIMEOUT_SECONDS", 0.5)
        for call in (_push(ANA), console_resolve.forget_usage_on_console(
                org_slug="acme", emails=[ANA])):
            start = time.monotonic()
            with pytest.raises(console_resolve.ConsoleUsageNoAnswer, match=r"^TimeoutError$"):
                await asyncio.wait_for(call, 5)
            assert 0.4 < time.monotonic() - start < 2


async def test_a_box_with_no_console_makes_no_call(monkeypatch, console) -> None:
    monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(console_resolve.ConsoleUsageUnavailable, match="unwired"):
        await _push(ANA)
    assert console.calls == []


# ── The flag, the window and the job ────────────────────────────────────────


@pytest.mark.parametrize(("raw", "on"), [
    ("", False), ("*", True), (ORG, True), (f" {ORG.upper()} ,x", True), (OTHER, False),
])
def test_the_flag_holds_org_ids(monkeypatch, raw, on) -> None:
    monkeypatch.setenv("USAGE_PUSH_ORGS", raw)
    get_settings.cache_clear()
    assert usage_push.push_allowed(ORG) is on
    assert usage_push.push_allowed("") is False
    get_settings.cache_clear()


def test_the_window_is_34_india_days() -> None:
    first, last = usage_push.window(datetime(2026, 12, 27, 18, 30, tzinfo=UTC))
    assert last == TODAY and last - first == timedelta(days=33)


def test_the_job_and_the_hooks_are_registered() -> None:
    usage_push.register(replace=True)
    assert worker.seed_hooks.count(usage_push.seed) == 1
    assert worker.prune_hooks.count(usage_push.prune_hook) == 1
    effect, policy = worker.effects()[usage_push.KIND]
    assert effect == "write" and "D279" in policy
    # A run ends far below the limit of the worker, so it holds no other kind.
    assert usage_push.BUDGET_S + console_resolve._USAGE_TIMEOUT_SECONDS < worker.HANDLER_TIMEOUT / 4
