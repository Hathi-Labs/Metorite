"""Task 7058, the gateway half: which organization the box names to the Console.

Spec: ``project-docs/specs/customer_console.md`` CP-2b, the notes of 2026-12-29.
The SQL of ``access.active_org_of`` runs on a real Postgres in
``test_signup_membership_under_rls.py``.
"""
from __future__ import annotations

import ast
import asyncio
import inspect

import httpx
import pytest

pytest.importorskip("fastapi")

from acb_auth import access, console_resolve
from acb_common.settings import get_settings

ORG = "11111111-2222-3333-4444-555555555555"
WHO = "priya@northwind.example"


@pytest.fixture
def box(monkeypatch):
    """A shared box: a deployment key and no organization key."""
    seen: list[httpx.Request] = []

    def answer(request):
        seen.append(request)
        return httpx.Response(200, json={"use_ai": True})

    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "https://console.metorite.test")
    monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", "")
    monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", "cc_depl_wxyz_" + "s" * 12)
    monkeypatch.setenv("CUSTOMER_CONSOLE_SANDBOX_KEY", "cc_depl_wxyz_" + "t" * 12)
    monkeypatch.setenv("CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY", "true")
    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    get_settings.cache_clear()
    console_resolve._session_orgs.clear()
    monkeypatch.setattr(console_resolve, "_new_http_client", lambda *a: httpx.AsyncClient(
        transport=httpx.MockTransport(answer)))
    yield seen
    console_resolve._session_orgs.clear()
    get_settings.cache_clear()


def _directory(monkeypatch, answer):
    asked = []

    async def active_org_of(email):
        asked.append(email)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(access, "active_org_of", active_org_of)
    return asked


async def _call(member=WHO):
    return await console_resolve.ai_allowed_on_console(member=member, member_proven=True)


async def test_an_ai_call_names_the_organization_of_the_directory(box, monkeypatch):
    asked = _directory(monkeypatch, (ORG, "northwind"))
    await _call()
    await _call(WHO.upper())
    assert [r.headers["X-CC-Session-Org"] for r in box] == ["northwind"] * 2
    assert asked == [WHO], "one model call must not cost one read"


async def test_a_member_door_names_it_too(box, monkeypatch):
    _directory(monkeypatch, (ORG, "northwind"))
    await console_resolve.seat_overview_on_console(actor_email=WHO)
    await console_resolve.invite_member_on_console(actor_email=WHO, member_email="n@x.example")
    await console_resolve.sandbox_admit_on_console(
        member=WHO, member_proven=True, kind="code", budget_s=5)
    assert [r.headers["X-CC-Session-Org"] for r in box] == ["northwind"] * 3


async def test_the_console_slug_wins_over_the_slug_of_the_box(box, monkeypatch):
    """The first org of a box is ``default`` here and ``dewin`` on the Console."""
    _directory(monkeypatch, (ORG, "default"))
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={ORG}")
    await _call()
    assert box[0].headers["X-CC-Session-Org"] == "dewin"


@pytest.mark.parametrize("answer", [None, RuntimeError("the directory is down")])
async def test_no_answer_sends_no_header_and_the_call_goes_on(box, monkeypatch, answer):
    _directory(monkeypatch, answer)
    status, _ = await _call()
    assert status == 200 and "X-CC-Session-Org" not in box[0].headers


async def test_a_failed_read_is_not_kept(box, monkeypatch):
    _directory(monkeypatch, RuntimeError("down"))
    await _call()
    _directory(monkeypatch, (ORG, "northwind"))
    await _call()
    assert box[1].headers["X-CC-Session-Org"] == "northwind"


async def test_a_slow_directory_does_not_hold_the_call(box, monkeypatch):
    async def slow(_email):
        await asyncio.sleep(30)

    monkeypatch.setattr(access, "active_org_of", slow)
    monkeypatch.setattr(console_resolve, "_SESSION_ORG_TIMEOUT_SECONDS", 0.01)
    status, _ = await _call()
    assert status == 200 and "X-CC-Session-Org" not in box[0].headers


async def test_an_organization_key_sends_no_header(box, monkeypatch):
    """The key fixes the organization, so there is nothing to compare."""
    asked = _directory(monkeypatch, (ORG, "northwind"))
    monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", "cc_live_abcd_" + "s" * 12)
    get_settings.cache_clear()
    await _call()
    assert "X-CC-Session-Org" not in box[0].headers and asked == []


def test_each_function_that_names_a_member_sends_the_organization():
    """A new client of the Router must not forget the check."""
    tree = ast.parse(inspect.getsource(console_resolve))
    calls = lambda f: {n.func.id for n in ast.walk(f)  # noqa: E731
                       if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    named = [f for f in tree.body if isinstance(f, ast.AsyncFunctionDef)
             and "_attribution_headers" in calls(f)]
    assert len(named) >= 7
    assert [f.name for f in named if "_session_org_headers" not in calls(f)] == []
