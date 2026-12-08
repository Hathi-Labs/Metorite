"""STU-CF-R3 C on a real database: ``cc.ai.complete`` of a custom screen (task 5549, R8).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-C. Code:
``gateway/routes/studio/screen_ai.py``. The hermetic half is
``test_studio_screen_ai.py``.

The real route runs on a phase-4 promoted scratch database, as the
non-privileged app role, so FORCE RLS binds. Each call binds its org as the
auth layer does. The packages come from the world of
``test_studio_action_door_r8.py`` (org A and org B). A fake router stands in
for ``acb_llm.context.acompletion_with_fallback`` and keeps each call. No real
model and no Console is called.

Run (one R8 suite at a time, because the ``promoted`` fixture drops
``<db>_h3rls``)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_studio_screen_ai_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Acceptance (R3-C).**

a. The cap counts only the ``ai`` rows of THIS org, THIS viewer and THIS app,
   this month. Rows of another viewer, of org B (with the same app id), of
   another app and of last month do not count. A viewer under the cap gets
   the answer. A viewer at the cap gets 429, and the router has no call.
b. A call writes ONE ``app_audit`` row of kind ``ai`` in the bound org, with
   the tokens, the cost and the model, and ``surface: screen``.
c. With ``STUDIO_SCREEN_AI_ORGS`` off, the route is 404, no model call runs
   and no row is written. With no proof of the BFF, the same holds.
d. A viewer of an install (J2a) gets 403 ``read_only``, and nothing runs.
e. The reservation (fix 1 of the review). The route writes the ``ai`` row
   with the estimate and ``outcome: reserved`` in a committed transaction
   BEFORE the model call. A timeout and a cancel settle the row as
   ``unknown`` to the bytes divided by 3, plus ``max_tokens``. A 403 of the
   Console sets 0 tokens and ``refused``.
f. The lock (fix 2). With the cap minus 1 token used, 6 calls at once
   through the ASGI app reach the router once, and the other 5 get 429
   ``ai_busy``, because the month is not full.
g. Busy is not full (P2-b). A viewer just under the cap with one open
   ``reserved`` row gets 429 ``ai_busy``. A viewer whose settled rows reach
   the cap gets 429 ``ai_budget_exhausted``.

**The mutations (R7).** See the hermetic half. C9 (no viewer in the month
SQL) turns a red. C1 (no AI flag check) turns c red. C10 (no reservation)
turns e and f red. C11 (no lock) turns f red. C12 (a timeout drops the
estimate) and C13 (a 403 is 503) turn e red. C14 (unknown keeps the full
bound) turns e red. C15 (busy is full) turns f and g red. C16 (the sums are
read before the lock) turns f red.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import direct_proof
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from fastapi import FastAPI, HTTPException
from gateway.routes.studio import actions, screen_ai
from sqlalchemy import text

from tests.unit import test_studio_package_viewer_r8 as j2a
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_studio_action_door_r8 import (  # noqa: F401
    ANA,
    BEN,
    _Request,
    _run,
    _user,
    world,
)

pytestmark = _DB_GATE

DIRECT_KEY = "r8-screen-ai-key-" + "k" * 30
ANSWER = "Two visits are open."
MODEL = "deepseek/deepseek-chat"
ASK = {"prompt": "Sum up the open visits.", "data": [{"site": "Plant 4"}]}

j2a_world = j2a.world


class _Resp(dict):
    def __init__(self) -> None:
        super().__init__(usage={"prompt_tokens": 90, "completion_tokens": 12})
        self.choices = [type("C", (), {"message": type("M", (), {"content": ANSWER})()})()]


def _path(pid: str) -> str:
    return f"/studio/apps/{pid}/screen/ai"


async def _ask(org: str, email: str, pid: str, body: Any = None, *, signed: bool = True,
               user: Any = None) -> tuple[int, Any]:
    """The real route, with a request that carries the proof of the BFF for
    *email* on the path of the route."""
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, email, "POST", _path(pid))
               } if signed else {}
    request = _Request(ASK if body is None else body, headers=headers, path=_path(pid))
    token = bind_tenant(org)
    try:
        got = await screen_ai.screen_ai(pid, request=request, user=user or _user(org, email))
        return 200, got
    except HTTPException as exc:
        return exc.status_code, exc.detail
    finally:
        release_tenant(token)


@pytest.fixture
def aiworld(world, monkeypatch):  # noqa: F811
    """The world of the door, with the screen SDK and the screen AI on, a
    direct key, and a fake router that keeps each call."""
    from acb_llm import context

    w = world
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(settings, "studio_screen_sdk_orgs", "*")
    monkeypatch.setattr(settings, "studio_screen_ai_orgs", "*", raising=False)
    w.router = []

    async def _router(**kw: Any) -> tuple[Any, str]:
        w.router.append(kw)
        return _Resp(), MODEL

    monkeypatch.setattr(context, "acompletion_with_fallback", _router)
    monkeypatch.setattr(screen_ai, "cost_from_response", lambda model, resp: 0.0042)
    return w


def _seed(w: Any, org: str, app: str, email: str, tokens: int, *, ago: str = "0 days",
          kind: str = "ai", outcome: str = "ran") -> None:
    """One ``app_audit`` row, written as the superuser, in *org*."""
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_audit (organization_id, app_id, user_email, kind, detail, tokens_in, "
            "tokens_out, model, at) VALUES (CAST(:o AS uuid), CAST(:a AS uuid), :e, :k, "
            "CAST(:d AS jsonb), :ti, 0, 'seed', now() - CAST(:ago AS interval))"),
            {"o": org, "a": app, "e": email, "k": kind, "ti": tokens, "ago": ago,
             "d": json.dumps({"surface": "screen", "outcome": outcome})})


def _ai_rows(w: Any, pid: str) -> list[tuple[Any, ...]]:
    """The ``ai`` rows of *pid* that the route wrote (model not ``seed``), as the superuser."""
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT organization_id::text, user_email, kind, tokens_in, tokens_out, cost_usd, "
            "model, detail FROM app_audit WHERE app_id = CAST(:p AS uuid) AND model <> 'seed' "
            "ORDER BY id"), {"p": pid}).all()
    return [(*r[:7], r[7] if isinstance(r[7], dict) else json.loads(r[7])) for r in rows]


def test_r8_the_cap_counts_only_this_org_and_this_viewer(aiworld) -> None:
    w = aiworld
    cap = screen_ai.MONTH_TOKENS
    # Each of these rows alone would put Ana at the cap, and none is hers here.
    _seed(w, w.a, w.pkg, BEN, cap)                       # another viewer, same app
    _seed(w, w.b, w.pkg, ANA, cap)                       # org B, same app id
    _seed(w, w.a, w.pkg2, ANA, cap)                      # another app of Ana
    _seed(w, w.a, w.pkg, ANA, cap, ago="40 days")        # last month
    _seed(w, w.a, w.pkg, ANA, cap, kind="action")        # not an AI row
    _seed(w, w.a, w.pkg, ANA.upper(), cap - 200)         # Ana, in other case

    async def used() -> int:
        async with tenant_session(w.a) as db:
            return await screen_ai.month_tokens(db, w.pkg, ANA)

    assert _run(w, used) == cap - 200
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert status == 200, got
    assert got == {"text": ANSWER, "usage": {"tokens_in": 90, "tokens_out": 12}}
    assert len(w.router) == 1
    # 102 more tokens: Ana is now at the cap, and the next call never reaches the model.
    _seed(w, w.a, w.pkg, ANA, 98)
    assert _run(w, used) == cap
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert status == 429 and got["code"] == "ai_budget_exhausted"
    assert len(w.router) == 1
    # The rows of Ben sit on the app of Ana. His own app still answers him.
    status, _got = _run(w, lambda: _ask(w.a, BEN, w.pkg_ben))
    assert status == 200 and len(w.router) == 2


def test_r8_a_call_writes_one_audit_row_with_tokens_cost_and_model(aiworld) -> None:
    w = aiworld
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert status == 200, got
    rows = _ai_rows(w, w.pkg)
    assert len(rows) == 1
    org, email, kind, tokens_in, tokens_out, cost, model, detail = rows[0]
    assert (org, email, kind, tokens_in, tokens_out, model) == (w.a, ANA, "ai", 90, 12, MODEL)
    assert float(cost) == pytest.approx(0.0042)
    assert detail == {"surface": "screen", "op": "ai.complete", "tier": "tier-fast",
                      "outcome": "ran"}
    assert "Plant 4" not in json.dumps(detail) and ANSWER not in json.dumps(detail)
    assert _ai_rows(w, w.pkg_b) == []


def test_r8_with_the_flag_off_or_no_proof_nothing_is_written(aiworld, monkeypatch) -> None:
    w = aiworld
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg, signed=False))
    assert status == 403 and got["code"] == "approval_required"
    monkeypatch.setattr(get_settings(), "studio_screen_ai_orgs", "")
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert (status, got) == (404, "Not found")
    monkeypatch.setattr(get_settings(), "studio_screen_ai_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_screen_sdk_orgs", "")
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert (status, got) == (404, "Not found")
    assert w.router == [] and _ai_rows(w, w.pkg) == []


def test_r8_a_package_of_org_a_names_nothing_in_org_b(aiworld) -> None:
    w = aiworld
    status, got = _run(w, lambda: _ask(w.b, ANA, w.pkg))
    assert (status, got) == (404, "Not found")
    assert w.router == [] and _ai_rows(w, w.pkg) == []


def test_r8_an_install_viewer_is_read_only(j2a_world, monkeypatch) -> None:
    """J2a: a viewer of an installed app spends no credit through it (choice 4)."""
    from acb_llm import context

    w = j2a_world
    calls: list[Any] = []

    async def _router(**kw: Any) -> tuple[Any, str]:
        calls.append(kw)
        return _Resp(), MODEL

    settings = get_settings()
    monkeypatch.setattr(settings, "studio_direct_key", DIRECT_KEY)
    monkeypatch.setattr(settings, "studio_screen_sdk_orgs", "*")
    monkeypatch.setattr(settings, "studio_screen_ai_orgs", "*", raising=False)
    monkeypatch.setattr(context, "acompletion_with_fallback", _router)

    async def go() -> tuple[int, Any]:
        return await _ask(w.a, j2a.ANA, w.pid, user=j2a._user(w.a, j2a.ANA))

    status, got = j2a._run(w, go)
    assert status == 403 and got["code"] == "read_only"
    assert calls == []
    with w.p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT count(*) FROM app_audit WHERE app_id = CAST(:p AS uuid) AND kind = 'ai'"),
            {"p": w.pid}).scalar_one()
    assert rows == 0


def _estimate(pid: str, body: Any = None) -> tuple[int, int]:
    """The estimate of the route for *body*, with a fixed token: each token has 16 characters."""
    b = ASK if body is None else body
    messages = screen_ai.messages_for(b["prompt"], b.get("data"), token="0" * 16)
    return screen_ai.estimate(messages, min(b.get("max_tokens", screen_ai.DEFAULT_MAX_TOKENS),
                                            2000))


def test_r8_the_row_is_reserved_and_committed_before_the_model_call(aiworld, monkeypatch) -> None:
    """e: while the router runs, another connection already reads the reserved row."""
    from acb_llm import context

    w = aiworld
    seen: list[Any] = []

    async def _router(**kw: Any) -> tuple[Any, str]:
        seen.append(_ai_rows(w, w.pkg))
        return _Resp(), MODEL

    monkeypatch.setattr(context, "acompletion_with_fallback", _router)
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert status == 200, got
    (during,) = seen
    assert len(during) == 1
    org, email, kind, tokens_in, tokens_out, cost, model, detail = during[0]
    assert (org, email, kind, model, float(cost)) == (w.a, ANA, "ai", "", 0.0)
    assert (tokens_in, tokens_out) == _estimate(w.pkg)
    assert detail == {"surface": "screen", "op": "ai.complete", "tier": "tier-fast",
                      "outcome": "reserved"}
    # After the call, the SAME row holds the real tokens.
    (after,) = _ai_rows(w, w.pkg)
    assert (after[3], after[4], after[6], after[7]["outcome"]) == (90, 12, MODEL, "ran")


def _unknown(pid: str) -> tuple[int, int]:
    """What an ``unknown`` row settles to: the bytes divided by 3, plus max_tokens."""
    return screen_ai.unknown_spend(*_estimate(pid))


def test_r8_a_timeout_settles_unknown_to_a_closer_guess(aiworld, monkeypatch) -> None:
    from acb_llm import context

    w = aiworld

    async def _slow(**kw: Any) -> tuple[Any, str]:
        await asyncio.sleep(5)
        return _Resp(), MODEL

    monkeypatch.setattr(context, "acompletion_with_fallback", _slow)
    monkeypatch.setattr(screen_ai, "CALL_TIMEOUT_S", 0.2)
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert status == 504 and got["code"] == "ai_timeout"
    (row,) = _ai_rows(w, w.pkg)
    assert (row[3], row[4]) == _unknown(w.pkg) and row[3] > 0
    assert row[3] == _estimate(w.pkg)[0] // 3 < _estimate(w.pkg)[0]
    assert row[7]["outcome"] == "unknown"
    # The guess counts toward the cap, as a settled row and not as a reservation.
    async def used() -> tuple[int, int]:
        async with tenant_session(w.a) as db:
            return await screen_ai.month_split(db, w.pkg, ANA)

    assert _run(w, used) == (sum(_unknown(w.pkg)), 0)


def test_r8_a_cancel_keeps_the_row_as_unknown(aiworld, monkeypatch) -> None:
    """A client that goes away cancels the request. The row stays and counts."""
    from acb_llm import context

    w = aiworld

    async def go() -> Any:
        entered = asyncio.Event()

        async def _hang(**kw: Any) -> tuple[Any, str]:
            entered.set()
            await asyncio.sleep(30)
            return _Resp(), MODEL

        monkeypatch.setattr(context, "acompletion_with_fallback", _hang)
        task = asyncio.ensure_future(_ask(w.a, ANA, w.pkg))
        await asyncio.wait_for(entered.wait(), timeout=10)
        task.cancel()
        try:
            await asyncio.wait_for(task, timeout=10)
        except asyncio.CancelledError:
            return "cancelled"
        return "not cancelled"

    assert _run(w, go) == "cancelled"
    (row,) = _ai_rows(w, w.pkg)
    assert (row[3], row[4]) == _unknown(w.pkg) != _estimate(w.pkg)
    assert row[7]["outcome"] == "unknown"


def test_r8_a_refusal_of_the_console_sets_0_tokens(aiworld, monkeypatch) -> None:
    from acb_llm import context
    from acb_llm.routed import RoutedRefusal

    w = aiworld

    async def _breaker(**kw: Any) -> tuple[Any, str]:
        raise RoutedRefusal(403, "breaker")

    monkeypatch.setattr(context, "acompletion_with_fallback", _breaker)
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert (status, got) == (403, {"code": "ai_refused", "message": screen_ai.AI_REFUSED_TEXT})
    (row,) = _ai_rows(w, w.pkg)
    assert (row[3], row[4], row[7]["outcome"]) == (0, 0, "refused")


def test_r8_six_calls_at_once_at_the_cap_minus_1_reach_the_router_once(aiworld, monkeypatch) -> None:
    """f: the advisory lock makes the read of the cap and the reservation one step."""
    import httpx
    from acb_auth import get_current_user
    from acb_llm import context

    w = aiworld
    _seed(w, w.a, w.pkg, ANA, screen_ai.MONTH_TOKENS - 1)
    calls: list[Any] = []

    async def _slow(**kw: Any) -> tuple[Any, str]:
        calls.append(kw)
        await asyncio.sleep(0.5)
        return _Resp(), MODEL

    monkeypatch.setattr(context, "acompletion_with_fallback", _slow)
    app = FastAPI()
    app.include_router(actions.router)

    async def _bound_user() -> Any:
        # The auth layer binds the org of the session. An async dependency runs
        # in the task of the request, so the route reads this binding.
        bind_tenant(w.a)
        return _user(w.a, ANA)

    app.dependency_overrides[get_current_user] = _bound_user
    headers = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, ANA, "POST", _path(w.pkg))}

    async def go() -> list[tuple[int, str]]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            answers = await asyncio.gather(*[
                client.post(_path(w.pkg), json=ASK, headers=headers) for _ in range(6)])
        return sorted((r.status_code, r.json().get("detail", {}).get("code", ""))
                      for r in answers)

    # The month is not full: the reservation of the first call fills it for now.
    assert _run(w, go) == [(200, "")] + [(429, "ai_busy")] * 5
    assert len(calls) == 1
    assert [r[7]["outcome"] for r in _ai_rows(w, w.pkg)] == ["ran"]


def test_r8_an_open_reservation_gives_ai_busy_and_a_full_month_does_not(aiworld) -> None:
    """g: a call in flight fills the month for now, so the answer is ``ai_busy``.
    Settled rows at the cap are a full month: ``ai_budget_exhausted``."""
    w = aiworld
    cap = screen_ai.MONTH_TOKENS
    _seed(w, w.a, w.pkg, ANA, cap - 10)                          # settled, just under
    _seed(w, w.a, w.pkg, ANA, 500, outcome="reserved")           # another call in flight

    async def split() -> tuple[int, int]:
        async with tenant_session(w.a) as db:
            return await screen_ai.month_split(db, w.pkg, ANA)

    assert _run(w, split) == (cap + 490, 500)
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert (status, got) == (429, {"code": "ai_busy", "message": screen_ai.BUSY_TEXT})
    assert w.router == []
    # The settled rows of Ben's app reach the cap: a full month.
    _seed(w, w.a, w.pkg_ben, BEN, cap)
    _seed(w, w.a, w.pkg_ben, BEN, 500, outcome="reserved")
    status, got = _run(w, lambda: _ask(w.a, BEN, w.pkg_ben))
    assert (status, got) == (429, {"code": "ai_budget_exhausted",
                                   "message": screen_ai.BUDGET_TEXT})
    assert w.router == [] and _ai_rows(w, w.pkg) == []


def test_r8_a_stranded_reservation_is_a_full_month_not_a_busy_one(aiworld) -> None:
    """h: a ``reserved`` row older than BUSY_WINDOW_S is stranded (a restart, or
    a failed settle). It still counts toward the cap, but it is not a call in
    flight, so the answer is ``ai_budget_exhausted`` and never ``ai_busy``."""
    w = aiworld
    cap = screen_ai.MONTH_TOKENS
    # The window stays near the call timeout: a call ends in about 60 s, and a
    # stranded row must stop being "busy" within minutes, not hours.
    assert 2 * screen_ai.CALL_TIMEOUT_S <= screen_ai.BUSY_WINDOW_S < 200
    old = "200 seconds"
    with w.p.admin_engine.connect() as c:
        into_month = c.execute(text(
            "SELECT extract(epoch FROM now() - date_trunc('month', now()))")).scalar_one()
    if into_month < 300:
        pytest.skip("the stranded row would fall in the month before")
    _seed(w, w.a, w.pkg, ANA, cap - 10)                                  # settled, just under
    _seed(w, w.a, w.pkg, ANA, 500, ago=old, outcome="reserved")          # stranded

    async def split() -> tuple[int, int]:
        async with tenant_session(w.a) as db:
            return await screen_ai.month_split(db, w.pkg, ANA)

    assert _run(w, split) == (cap + 490, 0)
    status, got = _run(w, lambda: _ask(w.a, ANA, w.pkg))
    assert (status, got) == (429, {"code": "ai_budget_exhausted",
                                   "message": screen_ai.BUDGET_TEXT})
    assert w.router == [] and _ai_rows(w, w.pkg) == []
