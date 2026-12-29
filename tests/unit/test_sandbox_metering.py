"""SBX-F16: the gateway half of the sandbox meter (SBX-7b, task 3806).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.9, done-when 7 and 8. The
Console half is SBX-7a (``customer_console.md`` §6A.17c,
``test_customer_console_sandbox_meter.py``).

Two halves:

* **Database-free (always runs).** ``metered_step`` around the three call
  sites (``start_build``, ``start_run``, ``compute_run``) on a fake broker,
  with a fake Console behind ``httpx.MockTransport``. So each test reads the
  real headers and the real body that the client sends.
* **R8** (``test_r8_*``): the client against the REAL Console app on a real
  Console database, through ``httpx.ASGITransport``. The card is a fixture
  row that the teardown deletes. No test sets a real price (SBX-G6).

The R8 proof of ``user_tool_runs.credits`` on a real tenant database is
``test_user_tool_registry.py::test_sbx7b_the_run_row_holds_the_billed_credits``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_sandbox_metering.py
"""
from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_auth import console_resolve
from acb_common import get_settings
from acb_skills import compute_run as cr
from acb_skills import sandbox_meter as sm
from acb_skills import tool_result_spill as trs
from orchestrator import sandbox_broker as broker

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_compute_run import (  # noqa: F401
    ORG,
    ROWS,
    THREAD,
    _clean,
    as_run,
    box,
)
from tests.unit.test_user_tool_build import (  # noqa: F401
    ENGINE_MEMBER,
    ENGINE_ORG,
    engine,
)

ROOT = Path(__file__).resolve().parents[2]
SLUG = "acme-sbx7b"
KEY = "cc_depl_sandboxmeterfixture.secret"
BILLED = "1.5000"
_REQUEST_ID = re.compile(
    r"^sbx-(build|run|compute)-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-"
    r"[0-9a-f]{12}$")


class FakeConsole:
    """The two doors of SBX-7a, in memory. Each request is kept, with its
    headers and its JSON body."""

    def __init__(self) -> None:
        self.requests: list[tuple[str, dict[str, str], dict[str, Any]]] = []
        self.slug = SLUG
        self.admit_status = 200
        self.admit_detail: Any = None
        self.record_statuses: list[int] = []
        self.raise_transport = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.raise_transport:
            raise httpx.ConnectError("console down", request=request)
        body = json.loads(request.content or b"{}")
        self.requests.append((request.url.path, dict(request.headers), body))
        if request.url.path == console_resolve.SANDBOX_ADMIT_DOOR:
            if self.admit_status != 200:
                return httpx.Response(self.admit_status, json={"detail": self.admit_detail})
            return httpx.Response(200, json={
                "request_id": f"sbx-{body['kind']}-{uuid.uuid4()}",
                "organization_id": str(uuid.uuid4()),
                "organization_slug": self.slug, "hold_credits": "0.0000"})
        status = self.record_statuses.pop(0) if self.record_statuses else 200
        if status != 200:
            return httpx.Response(status, json={"detail": {"reason": "x"}})
        return httpx.Response(200, json={
            "request_id": body["request_id"], "organization_id": str(uuid.uuid4()),
            "organization_slug": self.slug, "billed_credits": BILLED, "recorded": True})

    def client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handler))

    def paths(self) -> list[str]:
        return [p for p, _h, _b in self.requests]

    def records(self) -> list[dict[str, Any]]:
        return [b for p, _h, b in self.requests if p == console_resolve.SANDBOX_RECORD_DOOR]


@pytest.fixture
def console(monkeypatch: pytest.MonkeyPatch) -> FakeConsole:
    """The meter ON, the box wired with the sandbox key, and a fake Console.

    The slug of the bound org is the Console's slug. ``_bound_slug`` reads
    a real tenant database, and the R8 test of the registry proves it."""
    fake = FakeConsole()
    s = get_settings()
    monkeypatch.setattr(s, "customer_console_url", "http://console.test")
    monkeypatch.setattr(s, "customer_console_sandbox_key", KEY)
    monkeypatch.setattr(s, "sandbox_meter_mode", "on")
    monkeypatch.setattr(console_resolve, "_new_http_client", fake.client)
    monkeypatch.setattr(sm, "RECORD_BACKOFF_S", (0.0, 0.0))

    async def _slug(org: str) -> str | None:
        return SLUG

    monkeypatch.setattr(sm, "_bound_slug", _slug)
    return fake


@pytest.fixture
def proven(engine: Any) -> Any:  # noqa: F811
    """The step engine with a run context that holds the PROVEN member."""
    from acb_common import bind_run_context, run_context_scope

    with run_context_scope():
        bind_run_context(user=ENGINE_MEMBER, thread_id=engine.thread, member_verified=True)
        yield engine


def _acquires(e: Any) -> int:
    return sum(1 for c in e.broker.calls if c[0] == "acquire")


async def _build(e: Any) -> Any:
    async with e.ute.start_build({"crm:read"}):
        pass


async def _stored(e: Any) -> Any:
    async with e.ute.start_run(app_id=str(uuid.uuid4()), version=1) as run:
        await run._record("run", "succeeded", None, 0, 1, time.monotonic(), datetime.now(UTC))


# ── done-when 7: the mode, the key and the refusals ─────────────────────────


class TestTheModeOff:
    async def test_off_in_dev_a_tool_step_calls_no_console(
            self, proven: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        """Mode off in dev: nothing changes. No Console call, each step runs,
        and no row carries a ``credits`` argument.

        Mutation: meter the step with the mode off -> a Console call -> red."""
        calls: list[Any] = []
        monkeypatch.setattr(console_resolve, "_new_http_client",
                            lambda *a, **k: calls.append(1))
        assert sm.meter_mode() == "off"
        await _build(proven)
        await _stored(proven)
        assert _acquires(proven) == 2 and calls == []
        assert [r["phase"] for r in proven.stores.rows] == ["build", "run"]
        assert all("credits" not in r for r in proven.stores.rows)

    async def test_off_in_dev_compute_calls_no_console(
            self, box: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
        calls: list[Any] = []
        monkeypatch.setattr(console_resolve, "_new_http_client",
                            lambda *a, **k: calls.append(1))
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert isinstance(out, dict) and len(box["calls"]) == 1 and calls == []

    @pytest.mark.sandbox_meter_guard
    async def test_off_in_production_refuses_each_tool_step(
            self, proven: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        """Decision 9: mode off outside dev refuses each step, so production
        never runs an unmetered step. No acquire, no row.

        Mutation: drop the production check -> the steps run -> red."""
        monkeypatch.setattr(get_settings(), "acb_env", "prod")
        for start in (_build, _stored):
            with pytest.raises(sm.MeterRefused) as exc:
                await start(proven)
            assert exc.value.reason == sm.REASON_OFF
        assert _acquires(proven) == 0 and proven.stores.rows == []

    @pytest.mark.sandbox_meter_guard
    async def test_off_in_production_refuses_compute(
            self, box: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
        monkeypatch.setattr(get_settings(), "acb_env", "prod")
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.BLOCKED_TEXT and box["calls"] == []

    @pytest.mark.sandbox_meter_guard
    async def test_off_in_dev_with_the_real_rule_runs(self, box: Any,  # noqa: F811
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
        """The real production rule reads ``acb_env``: dev runs the step."""
        monkeypatch.setattr(get_settings(), "acb_env", "dev")
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert isinstance(out, dict) and len(box["calls"]) == 1

    def test_an_unknown_mode_reads_as_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for raw, want in (("on", "on"), (" ON ", "on"), ("yes", "off"), ("", "off"),
                          ("included", "included"), (" Included ", "included"),
                          ("include", "off"), ("on,included", "off")):
            monkeypatch.setattr(get_settings(), "sandbox_meter_mode", raw)
            assert sm.meter_mode() == want
        assert frozenset({"off", "on", "included"}) == sm.MODES


class _Logs:
    """A stand-in for the meter's logger. It keeps each line and its fields."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def _keep(self, level: str) -> Any:
        return lambda event, **fields: self.lines.append((level, event, fields))

    def __getattr__(self, level: str) -> Any:
        return self._keep(level)

    def named(self, event: str) -> list[dict[str, Any]]:
        return [f for _lvl, e, f in self.lines if e == event]


@pytest.fixture
def no_console(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Mode ``included``, no sandbox key, and a Console client that fails on
    each call. The list holds the name of each call that reached it."""
    calls: list[str] = []
    s = get_settings()
    monkeypatch.setattr(s, "customer_console_url", "http://console.test")
    monkeypatch.setattr(s, "customer_console_sandbox_key", "")
    monkeypatch.setattr(s, "sandbox_meter_mode", "included")

    def _boom(name: str) -> Any:
        def _call(*_a: Any, **_k: Any) -> Any:
            calls.append(name)
            raise AssertionError(f"the mode included called {name}")
        return _call

    for name in ("_new_http_client", "sandbox_admit_on_console",
                 "sandbox_record_on_console", "sandbox_meter_credential"):
        monkeypatch.setattr(console_resolve, name, _boom(name))
    monkeypatch.setattr(sm, "_bound_slug", _boom("_bound_slug"))
    return calls


class TestTheModeIncluded:
    """Task 5511 (owner 2026-12-06): the sandbox is part of each subscription.
    Only the AI usage goes to the Console. ``included`` runs each step, also
    in production, with no Console call and no key."""

    @pytest.mark.sandbox_meter_guard
    async def test_included_in_production_runs_each_tool_step_with_no_console(
            self, proven: Any, no_console: list[str],
            monkeypatch: pytest.MonkeyPatch) -> None:
        """Mutation: treat ``included`` as ``on`` -> a Console call -> red.
        Mutation: treat it as ``off`` -> a refusal in production -> red."""
        monkeypatch.setattr(get_settings(), "acb_env", "prod")
        logs = _Logs()
        monkeypatch.setattr(sm, "_log", logs)
        assert sm.meter_mode() == "included"
        await _build(proven)
        await _stored(proven)
        assert no_console == []
        assert _acquires(proven) == 2
        assert [r["phase"] for r in proven.stores.rows] == ["build", "run"]
        assert all("credits" not in r for r in proven.stores.rows)
        lines = logs.named("sandbox.meter.included")
        assert [(f["kind"], f["outcome"]) for f in lines] == [("build", "ok"), ("run", "ok")]
        assert all(f["org"] == ENGINE_ORG and isinstance(f["seconds"], int) for f in lines)
        assert logs.named("sandbox.meter.refused") == []

    @pytest.mark.sandbox_meter_guard
    async def test_included_in_production_runs_compute_with_no_console(
            self, box: Any, no_console: list[str],  # noqa: F811
            monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(get_settings(), "acb_env", "prod")
        logs = _Logs()
        monkeypatch.setattr(sm, "_log", logs)
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert isinstance(out, dict) and len(box["calls"]) == 1
        assert no_console == []
        lines = logs.named("sandbox.meter.included")
        assert [(f["kind"], f["outcome"]) for f in lines] == [("compute", "ok")]

    async def test_included_logs_one_line_on_a_fault_with_no_code(
            self, no_console: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
        """A fault in the step still writes the one line, with the seconds.
        The line holds the org, the kind, the seconds and the outcome only."""
        logs = _Logs()
        monkeypatch.setattr(sm, "_log", logs)
        with pytest.raises(RuntimeError):
            async with sm.metered_step("compute", 10, org=ORG) as step:
                assert step.metered is False

                async def _work() -> None:
                    raise RuntimeError("print('secret code')")

                await step.run(_work())
        assert no_console == []
        lines = [(lvl, e, f) for lvl, e, f in logs.lines]
        assert len(lines) == 1
        level, event, fields = lines[0]
        assert (level, event) == ("info", "sandbox.meter.included")
        assert set(fields) == {"org", "kind", "seconds", "outcome"}
        assert fields["outcome"] == "fault" and fields["kind"] == "compute"
        assert fields["seconds"] >= 0 and "secret" not in json.dumps(fields)

    async def test_included_logs_a_cancel(self, no_console: list[str],
                                          monkeypatch: pytest.MonkeyPatch) -> None:
        logs = _Logs()
        monkeypatch.setattr(sm, "_log", logs)

        async def _step() -> None:
            async with sm.metered_step("run", 10, org=ORG) as step:
                await step.run(asyncio.sleep(30))

        task = asyncio.ensure_future(_step())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert [f["outcome"] for f in logs.named("sandbox.meter.included")] == ["cancelled"]
        assert no_console == []

    @pytest.mark.sandbox_meter_guard
    async def test_off_in_production_still_refuses_and_on_still_asks(
            self, box: Any, no_console: list[str],  # noqa: F811
            monkeypatch: pytest.MonkeyPatch) -> None:
        """The two old modes keep their rules beside ``included``."""
        monkeypatch.setattr(get_settings(), "acb_env", "prod")
        monkeypatch.setattr(get_settings(), "sandbox_meter_mode", "off")
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.BLOCKED_TEXT and box["calls"] == []
        monkeypatch.setattr(get_settings(), "sandbox_meter_mode", "on")
        with pytest.raises(AssertionError):
            async with sm.metered_step("compute", 10, org=ORG):
                pass
        assert no_console, "mode on reaches the Console client"


class TestTheRefusals:
    async def test_no_price_never_acquires_a_tool_container(
            self, proven: Any, console: FakeConsole) -> None:
        """Done-when 7: with no price the Console answers 409
        ``sandbox_unpriced``. No step calls ``acquire_tool``, and the chat
        gets the fixed text.

        Mutation: acquire before the admit -> an acquire -> red."""
        console.admit_status, console.admit_detail = 409, {"reason": "sandbox_unpriced"}
        for start in (_build, _stored):
            with pytest.raises(sm.MeterRefused) as exc:
                await start(proven)
            assert exc.value.text == sm.UNPRICED_TEXT
        assert _acquires(proven) == 0 and proven.stores.rows == []
        assert console.records() == [], "no admit, so no record"

    async def test_no_price_never_calls_run_compute(self, box: Any,  # noqa: F811
                                                    console: FakeConsole) -> None:
        console.admit_status, console.admit_detail = 409, {"reason": "sandbox_unpriced"}
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.UNPRICED_TEXT and box["calls"] == []
        assert console.records() == []
        assert box["redis"].n and set(box["redis"].n.values()) == {0}, "the slot came back"

    async def test_an_org_at_its_cap_is_refused(self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        console.admit_status = 402
        console.admit_detail = {"reason": "insufficient_credits"}
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.CAP_TEXT and box["calls"] == []

    async def test_the_run_limit_has_its_own_text(self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        """Task 6028: the limit stops this run only, so no admin is named.

        Mutation: answer the text of any other refusal -> red."""
        console.admit_status, console.admit_detail = 403, {"reason": "run_ceiling_exceeded"}
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.RUN_LIMIT_TEXT and box["calls"] == []
        assert "new message" in out and "admin" not in out

    async def test_an_org_at_its_cap_gets_no_tool_container(
            self, proven: Any, console: FakeConsole) -> None:
        console.admit_status = 402
        with pytest.raises(sm.MeterRefused) as exc:
            await _build(proven)
        assert exc.value.text == sm.CAP_TEXT and _acquires(proven) == 0

    async def test_an_unset_key_refuses_with_no_request(
            self, box: Any, console: FakeConsole, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
        """Mutation: send the deployment key when the sandbox key is unset ->
        a request -> red."""
        monkeypatch.setattr(get_settings(), "customer_console_sandbox_key", "")
        monkeypatch.setattr(get_settings(), "customer_console_deployment_key", "cc_depl_x.y")
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.BLOCKED_TEXT
        assert console.requests == [] and box["calls"] == []

    @pytest.mark.parametrize("status", [500, 503, 401, 429, 403])
    async def test_a_console_fault_refuses(self, box: Any, console: FakeConsole,  # noqa: F811
                                           status: int) -> None:
        console.admit_status = status
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == (sm.BLOCKED_TEXT if status == 403 else sm.UNAVAILABLE_TEXT) and box["calls"] == []

    async def test_a_transport_fault_refuses(self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        console.raise_transport = True
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.UNAVAILABLE_TEXT and box["calls"] == []

    async def test_one_lost_connection_does_not_refuse(
            self, box: Any, console: FakeConsole, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
        """Task 6028: an admit that opened no connection gets one more try.
        A read timeout gets none, because the Console may hold the credits.

        Mutations: drop the retry, or retry each fault -> red."""
        monkeypatch.setattr(sm, "CHECK_RETRY_S", 0.0)
        real, faults, tries = console.handler, [httpx.ConnectError("down")], []

        def handler(request: httpx.Request) -> httpx.Response:
            tries.append(request.url.path)
            if faults:
                raise faults.pop()
            return real(request)

        monkeypatch.setattr(console, "handler", handler)
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert isinstance(out, dict) and len(box["calls"]) == 1
        assert len(console.records()) == 1, "the run is metered"
        faults.append(httpx.ReadTimeout("slow"))
        tries.clear()
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.UNAVAILABLE_TEXT and len(tries) == 1

    async def test_one_database_fault_of_the_slug_does_not_refuse(
            self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Task 6028: the slug read gets one more try, and no third.

        Mutation: return ``None`` on the first fault -> red."""
        import contextlib

        from acb_common import db as acb_db

        opened: list[str] = []
        fails, fault = 1, ConnectionError("gone")

        class _Db:
            async def execute(self, *a: Any) -> Any:
                if len(opened) <= fails:
                    raise fault
                return type("R", (), {"first": lambda self: (SLUG,)})()

        @contextlib.asynccontextmanager
        async def session(org: str) -> Any:
            opened.append(org)
            yield _Db()

        monkeypatch.setattr(acb_db, "tenant_session", session)
        monkeypatch.setattr(sm, "CHECK_RETRY_S", 0.0)
        assert await sm._bound_slug(ORG) == SLUG and opened == [ORG, ORG]
        opened.clear()
        fails = 9
        assert await sm._bound_slug(ORG) is None and opened == [ORG, ORG]
        # Postgres closed the connection in the middle of the read.
        from sqlalchemy.exc import DBAPIError

        for invalidated, tries in ((True, 2), (False, 1)):
            fault = DBAPIError("SELECT", {}, Exception("x"), connection_invalidated=invalidated)
            opened.clear()
            assert await sm._bound_slug(ORG) is None and len(opened) == tries
        # A fault that is no lost connection gets no second try.
        fault = RuntimeError("no tenant")
        opened.clear()
        assert await sm._bound_slug(ORG) is None and opened == [ORG]

    async def test_an_unproven_member_refuses_with_no_request(
            self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        """Only a PROVEN member may pick the org that pays (H-73).

        Mutation: send the claimed member -> a request -> red."""
        from acb_common import bind_run_context

        bind_run_context(user="ann@a.test", thread_id="t-1", member_verified=False)
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.NO_MEMBER_TEXT
        assert console.requests == [] and box["calls"] == []

    async def test_the_client_sends_no_unproven_member(self, console: FakeConsole) -> None:
        """The second lock, in the client: an unproven or empty member costs
        no request, on both doors.

        Mutation: drop the proof check of ``_post_sandbox_door`` -> red."""
        for proven_, who in ((False, "ann@a.test"), (True, ""), (True, "  ")):
            with pytest.raises(console_resolve.ConsoleSandboxUnavailable):
                await console_resolve.sandbox_admit_on_console(
                    member=who, member_proven=proven_, kind="run", budget_s=5)
            with pytest.raises(console_resolve.ConsoleSandboxUnavailable):
                await console_resolve.sandbox_record_on_console(
                    member=who, member_proven=proven_, request_id=f"sbx-run-{uuid.uuid4()}",
                    kind="run", seconds=1, outcome="ok")
        assert console.requests == []

    async def test_an_org_mismatch_refuses_and_gives_the_hold_back(
            self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        """Decision 2: the Console org is compared by SLUG, and a mismatch
        refuses. The step posts a record of 0 seconds, so the hold of the
        other org goes back at once.

        Mutation: drop the slug compare -> the step runs -> red."""
        console.slug = "another-org"
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == sm.BLOCKED_TEXT and box["calls"] == []
        assert [(r["seconds"], r["outcome"]) for r in console.records()] == [
            (0, sm.REASON_MISMATCH)]

    async def test_an_org_mismatch_gets_no_tool_container(
            self, proven: Any, console: FakeConsole) -> None:
        console.slug = "another-org"
        with pytest.raises(sm.MeterRefused) as exc:
            await _build(proven)
        assert exc.value.reason == sm.REASON_MISMATCH and _acquires(proven) == 0
        assert [r["seconds"] for r in console.records()] == [0]


# ── done-when 7: one record at each step end ────────────────────────────────


def _check_pairs(console: FakeConsole, budgets: list[tuple[str, int]],
                 members: tuple[str, ...]) -> None:
    """One admit and one record for each step, in order, with the contract
    of the SBX-7a doors."""
    assert console.paths() == [console_resolve.SANDBOX_ADMIT_DOOR,
                               console_resolve.SANDBOX_RECORD_DOOR] * len(budgets)
    admits = [b for p, _h, b in console.requests if p == console_resolve.SANDBOX_ADMIT_DOOR]
    assert [(a["kind"], a["budget_s"]) for a in admits] == budgets
    for _p, headers, _b in console.requests:
        assert headers["authorization"] == f"Bearer {KEY}"
        assert headers["x-cc-member-proven"] == "1"
        assert headers["x-cc-member"] in members
    records = console.records()
    assert [r["kind"] for r in records] == [k for k, _b in budgets]
    for (_kind, budget), rec in zip(budgets, records, strict=True):
        assert set(rec) == {"request_id", "kind", "seconds", "outcome"}
        assert "run_id" not in rec and "credits" not in rec
        assert _REQUEST_ID.fullmatch(rec["request_id"]) and rec["outcome"] == "ok"
        assert isinstance(rec["seconds"], int)
        assert 0 <= rec["seconds"] <= budget + sm.SANDBOX_RECORD_SLACK_S


class TestTheRecord:
    async def test_each_tool_step_posts_one_admit_and_one_record(
            self, proven: Any, console: FakeConsole) -> None:
        """Each step end posts one record. The admit carries the kind, the
        budget and the proven member. The record carries the request id of
        the admit, whole seconds and an outcome, and NO ``run_id`` and no
        credits. Both present the sandbox key, never the Router key.

        Mutation: add ``run_id`` to the record body -> red."""
        await _build(proven)
        await _stored(proven)
        _check_pairs(console, [("build", proven.ute._build_lease_s(600)),
                               ("run", proven.ute.RUN_BUDGET_S)], (ENGINE_MEMBER,))

    async def test_each_compute_call_posts_one_admit_and_one_record(
            self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)], timeout_s=20)
        assert isinstance(out, dict) and len(box["calls"]) == 1
        _check_pairs(console, [("compute", 20 + cr.COMPUTE_LEASE_SLACK_S)], ("ann@a.test",))

    async def test_the_billed_credits_reach_the_build_and_run_rows(
            self, proven: Any, console: FakeConsole) -> None:
        """Done-when 8 (decision 6): the figure the record answered goes into
        ``record_run(credits=...)`` on the build row and on the run row of a
        stored run. Both rows are written after the release.

        Mutation: write the build row before the record -> no credits -> red."""
        await _build(proven)
        await _stored(proven)
        rows = proven.stores.rows
        assert [(r["phase"], r.get("credits")) for r in rows] == [
            ("build", Decimal(BILLED)), ("run", Decimal(BILLED))]
        assert [c[0] for c in proven.broker.calls].count("release") == 2

    async def test_a_fault_and_a_cancel_of_a_tool_step_each_post_a_record(
            self, proven: Any, console: FakeConsole) -> None:
        """Done-when 7: a record also on a fault and on a cancel.

        Mutation: record only on success -> red."""
        with pytest.raises(RuntimeError):
            async with proven.ute.start_build({"crm:read"}):
                raise RuntimeError("boom")

        started = asyncio.Event()

        async def hold() -> None:
            async with proven.ute.start_run(app_id=str(uuid.uuid4()), version=1):
                started.set()
                await asyncio.sleep(60)

        task = asyncio.create_task(hold())
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert [(r["kind"], r["outcome"]) for r in console.records()] == [
            ("build", "fault"), ("run", "cancelled")]
        assert [c[0] for c in proven.broker.calls].count("release") == 2

    async def test_a_fault_of_compute_posts_a_record(self, box: Any,  # noqa: F811
                                                     console: FakeConsole) -> None:
        box["raises"] = RuntimeError("compute fault")
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == "compute_run: the run failed. Try again later."
        assert [(r["kind"], r["outcome"]) for r in console.records()] == [("compute", "fault")]

    async def test_a_broker_refusal_records_zero_seconds(
            self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        box["raises"] = broker.SandboxBusy("full")
        out = await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert out == cr.NOT_STARTED
        assert [(r["seconds"], r["outcome"]) for r in console.records()] == [(0, "fault")]

    async def test_a_start_fault_tells_the_next_step(
            self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        """Task 6028. Mutation: one text for each class -> red."""
        for exc, want in ((broker.SandboxUnavailable, cr.NOT_STARTED),
                          (broker.SandboxLost, cr.LOST),
                          (broker.SandboxRefused, cr.REFUSED_START)):
            box["raises"] = exc("did not settle")
            assert await cr.compute_run("print(1)", [box["keep"](ROWS)]) == want

    async def test_a_record_tries_three_times_with_one_request_id(
            self, box: Any, console: FakeConsole) -> None:  # noqa: F811
        """Decision 6: a 5xx tries again with the same request id, 3 tries in
        all. A 409 ``sandbox_no_admit`` stops at once.

        Mutation: one try only -> red. A new id on a retry -> red."""
        console.record_statuses = [503, 502, 200]
        await cr.compute_run("print(1)", [box["keep"](ROWS)])
        ids = {r["request_id"] for r in console.records()}
        assert len(console.records()) == 3 and len(ids) == 1
        console.requests.clear()
        console.record_statuses = [409]
        await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert len(console.records()) == 1
        console.requests.clear()
        console.record_statuses = [503, 503, 503, 503]
        await cr.compute_run("print(1)", [box["keep"](ROWS)])
        assert len(console.records()) == sm.RECORD_TRIES

    async def test_the_queue_limit_stops_the_wait_and_records_zero(
            self, proven: Any, console: FakeConsole, monkeypatch: pytest.MonkeyPatch) -> None:
        """The SBX-7a contract: the wait for a container stops after
        ``SANDBOX_MAX_QUEUE_S``, and the step records 0 seconds.

        Mutation: drop the wait limit -> the test hangs past its timeout."""
        monkeypatch.setattr(sm, "SANDBOX_MAX_QUEUE_S", 0.05)

        async def slow() -> Any:
            await asyncio.sleep(30)

        monkeypatch.setattr(proven.broker, "acquire_tool", slow)
        with pytest.raises(sm.MeterRefused) as exc:
            await asyncio.wait_for(_build(proven), 5)
        assert exc.value.text == sm.QUEUE_TEXT
        assert [(r["seconds"], r["outcome"]) for r in console.records()] == [
            (0, sm.REASON_QUEUE)]
        assert proven.stores.rows == [], "no lease, so no build row"

    def test_the_seconds_are_whole_and_clamped(self) -> None:
        """Decision 4: wall seconds rounded up. Never more than the budget
        plus the slack, and never more than the Console takes (3,660)."""
        step = sm.MeteredStep(kind="run", budget_s=10, org="o", metered=True)
        assert step.seconds() == 0
        step._lease_start, step._lease_end = 100.0, 100.2
        assert step.seconds() == 1
        step._lease_end = 1000.0
        assert step.seconds() == 10 + sm.SANDBOX_RECORD_SLACK_S
        step.budget_s = sm.SANDBOX_MAX_BUDGET_S
        step._lease_end = 100.0 + 10_000
        assert step.seconds() == sm.SANDBOX_MAX_BUDGET_S + sm.SANDBOX_RECORD_SLACK_S
        step.void()
        assert step.seconds() == 0


# ── the source fences ───────────────────────────────────────────────────────


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _is_metered_with(node: ast.AST) -> bool:
    if not isinstance(node, ast.AsyncWith):
        return False
    for item in node.items:
        call = item.context_expr
        if isinstance(call, ast.Call):
            f = call.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if name == "metered_step":
                return True
    return False


def _lease_calls() -> list[tuple[str, int, bool]]:
    found: list[tuple[str, int, bool]] = []
    for root in ("apps", "packages"):
        for path in sorted((ROOT / root).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if "/tests/" in rel or ".venv" in path.parts or path.name == "sandbox_broker.py":
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "acquire_tool" not in text and "run_compute" not in text:
                continue
            tree = ast.parse(text)
            parents = _parents(tree)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                f = node.func
                name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                if name not in ("acquire_tool", "run_compute"):
                    continue
                up, inside = parents.get(node), False
                while up is not None:
                    if _is_metered_with(up):
                        inside = True
                        break
                    up = parents.get(up)
                found.append((f"{rel}:{node.lineno}", node.lineno, inside))
    return found


def test_every_lease_call_is_inside_metered_step() -> None:
    """Done-when 7: a source scan proves that every call of ``acquire_tool``
    and ``run_compute`` outside the broker sits inside
    ``async with metered_step(...)``.

    Mutation: move ``acquire_tool()`` above the ``async with`` -> red."""
    calls = _lease_calls()
    assert len(calls) >= 3, calls  # two acquire_tool and one run_compute
    assert [c[0] for c in calls if not c[2]] == []


def test_the_sandbox_key_never_reaches_the_broker_or_a_child() -> None:
    """Decision 2 (🔴): the ``sandbox_meter`` key stays in the gateway
    process. The broker never names it, no child env carries it, and only
    the Console client reads the value.

    Mutation: read the key in the broker, or copy it into ``docker_env`` ->
    red."""
    from acb_common import child_env

    broker_src = (ROOT / "apps/services/orchestrator/orchestrator/sandbox_broker.py"
                  ).read_text(encoding="utf-8")
    for word in ("customer_console_sandbox_key", "CUSTOMER_CONSOLE_SANDBOX_KEY",
                 "sandbox_meter", "console_resolve"):
        assert word not in broker_src, word
    os.environ["CUSTOMER_CONSOLE_SANDBOX_KEY"] = KEY
    try:
        for env in (child_env.child_env(), child_env.docker_env()):
            assert "CUSTOMER_CONSOLE_SANDBOX_KEY" not in env
            assert KEY not in env.values()
    finally:
        os.environ.pop("CUSTOMER_CONSOLE_SANDBOX_KEY", None)
    readers = []
    for root in ("apps", "packages"):
        for path in (ROOT / root).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if "/tests/" in rel or ".venv" in path.parts:
                continue
            if "customer_console_sandbox_key" in path.read_text(encoding="utf-8",
                                                                errors="ignore"):
                readers.append(rel)
    # secret_check.py only lists the setting name as optional. It reads no value.
    assert sorted(readers) == ["packages/acb_auth/acb_auth/console_resolve.py",
                               "packages/acb_auth/acb_auth/secret_check.py",
                               "packages/acb_common/acb_common/settings.py"]


def test_the_limits_match_the_console() -> None:
    """The queue limit, the budget limit and the slack are a contract with
    the Console doors and its sweeper (SBX-7a)."""
    pytest.importorskip("fastapi")
    from customer_console import credits as cc_credits
    from customer_console import main as cc_main

    assert sm.SANDBOX_MAX_QUEUE_S == cc_main.SANDBOX_MAX_QUEUE_S
    assert sm.SANDBOX_MAX_BUDGET_S == cc_main.SANDBOX_MAX_BUDGET_S
    assert sm.SANDBOX_RECORD_SLACK_S == cc_credits.SANDBOX_RECORD_SLACK_S


def test_the_chat_texts_are_fixed() -> None:
    """Decision 7: three fixed texts, word for word."""
    assert sm.CAP_TEXT == ("The sandbox did not start. Your organization has no AI "
                           "credits left. Ask an admin of your organization to get "
                           "more credits.")
    assert sm.UNPRICED_TEXT == "The sandbox is not priced yet, so nothing ran."
    assert sm.UNAVAILABLE_TEXT == ("The sandbox could not check credits, so nothing ran. "
                                   "Try once more in a minute. If it fails again, an admin "
                                   "can contact support.")
    # Task 6028: each refusal that a second try cannot repair says so.
    assert "same answer" in sm.BLOCKED_TEXT and "Sign in" in sm.NO_MEMBER_TEXT


# ── R8: the client against the real Console doors ───────────────────────────

_CC_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
_CC_BOX = "sbx7b-gateway-suite-box"
_CC_OP = "test-operator-token"
_r8 = pytest.mark.skipif(not _CC_URL, reason=(
    "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. A skip "
    "here is not a pass; CI must set it."))


@pytest.fixture
def real_console(monkeypatch: pytest.MonkeyPatch, as_run: Any) -> Any:  # noqa: F811
    """The real Console app on the real Console database, one org on a box,
    a key with ``sandbox_meter`` only, and a fixture card that the teardown
    deletes. The gateway's client reaches the app through ASGI."""
    pytest.importorskip("fastapi")
    from customer_console.auth import SANDBOX_METER_CAPABILITY
    from customer_console.credits import SANDBOX_TASK, SANDBOX_TIER
    from customer_console.main import app as console_app
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text

    from tests.unit._customer_console_ladder import (
        apply_ladder,
        ensure_deployment,
        mint_deployment_key,
    )

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", _CC_OP)
    monkeypatch.delenv("CUSTOMER_CONSOLE_SPEND_GATE", raising=False)
    eng = create_engine(_CC_URL, future=True)
    with eng.begin() as c:
        apply_ladder(c)
        box_id = ensure_deployment(c, label=_CC_BOX)
        c.execute(text("DELETE FROM tier_rate_card WHERE tier = :t"), {"t": SANDBOX_TIER})
        key = mint_deployment_key(c, deployment_id=box_id,
                                  capabilities=[SANDBOX_METER_CAPABILITY])
    slug = f"sbx7b-{uuid.uuid4().hex[:8]}"
    member = f"ann@{slug}.example"
    op = {"Authorization": f"Bearer {_CC_OP}"}
    tc = TestClient(console_app)
    r = tc.post("/orgs/provision", headers=op, json={
        "slug": slug, "name": "N", "owner_email": member, "core_seats": 2,
        "deployment_label": _CC_BOX})
    assert r.status_code == 200, r.text
    org_id = r.json()["organization_id"]
    assert tc.post("/credits/grant", headers=op,
                   json={"org_slug": slug, "credits": "100"}).status_code == 200
    as_run(member=member)
    s = get_settings()
    monkeypatch.setattr(s, "customer_console_url", "http://console.test")
    monkeypatch.setattr(s, "customer_console_sandbox_key", key)
    monkeypatch.setattr(s, "sandbox_meter_mode", "on")
    monkeypatch.setattr(console_resolve, "_new_http_client", lambda timeout=None: (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=console_app))))
    state = {"slug": slug}

    async def _slug(org: str) -> str | None:
        return state["slug"]

    monkeypatch.setattr(sm, "_bound_slug", _slug)

    def card(mode: str, rate: str) -> None:
        with eng.begin() as c:
            c.execute(text(
                "INSERT INTO tier_rate_card (tier, task, unit, credits_per_unit, "
                " pricing_mode, effective_from) "
                "VALUES (:t, :task, 'seconds', :r, :m, now() - interval '1 second')"),
                {"t": SANDBOX_TIER, "task": SANDBOX_TASK, "r": Decimal(rate), "m": mode})

    def usage() -> list[Any]:
        with eng.begin() as c:
            return list(c.execute(text(
                "SELECT task, unit, quantity, billed_credits, run_id, user_email "
                "FROM usage_event WHERE organization_id = CAST(:o AS uuid) "
                "AND task = :t ORDER BY created_at"), {"o": org_id, "t": SANDBOX_TASK}))

    def holds() -> int:
        with eng.begin() as c:
            return int(c.execute(text(
                "SELECT count(*) FROM credit_ledger WHERE organization_id = CAST(:o AS uuid) "
                "AND ref LIKE 'sbx-%' AND reason = 'hold' AND NOT EXISTS ("
                " SELECT 1 FROM credit_ledger r WHERE r.organization_id = credit_ledger."
                "organization_id AND r.ref = credit_ledger.ref AND r.reason = 'release')"),
                {"o": org_id}).scalar_one())

    def keep(text_: str) -> str:
        return trs._keep((ORG, member, THREAD), text_, False, "crm_list_records")

    yield type("W", (), {"card": staticmethod(card), "usage": staticmethod(usage),
                         "holds": staticmethod(holds), "keep": staticmethod(keep),
                         "state": state, "member": member})
    with eng.begin() as c:
        c.execute(text("DELETE FROM tier_rate_card WHERE tier = :t"), {"t": SANDBOX_TIER})
    eng.dispose()


@_r8
async def test_r8_no_card_refuses_at_the_real_door(real_console: Any, box: Any) -> None:  # noqa: F811
    """Done-when 7 on the real door: no card, so 409 ``sandbox_unpriced``.
    The step never calls ``run_compute``, and the Console wrote no row."""
    out = await cr.compute_run("print(1)", [real_console.keep(ROWS)])
    assert out == sm.UNPRICED_TEXT and box["calls"] == []
    assert real_console.usage() == [] and real_console.holds() == 0


@_r8
async def test_r8_a_priced_step_draws_once_with_the_real_doors(
        real_console: Any, box: Any) -> None:  # noqa: F811
    """The whole contract end to end: the admit, the slug compare, the lease,
    the record with whole seconds and no run id, one ``usage_event`` (task
    ``sandbox``, unit ``seconds``) on the real Console database, and the
    hold released. The fixture price is half a credit for each second.

    Mutation: send ``run_id`` in the record body -> the real door answers
    422 -> no usage row -> red."""
    real_console.card("priced", "0.5")
    out = await cr.compute_run("print(1)", [real_console.keep(ROWS)], timeout_s=5)
    assert isinstance(out, dict) and len(box["calls"]) == 1
    (row,) = real_console.usage()
    assert (row.task, row.unit) == ("sandbox", "seconds")
    assert row.user_email == real_console.member
    seconds = int(row.quantity)
    assert 0 <= seconds <= 5 + cr.COMPUTE_LEASE_SLACK_S + sm.SANDBOX_RECORD_SLACK_S
    assert Decimal(row.billed_credits) == Decimal("0.5") * seconds
    assert real_console.holds() == 0, "the record released the hold"


@_r8
async def test_r8_an_absorbed_card_bills_zero_and_a_slug_mismatch_refuses(
        real_console: Any, box: Any) -> None:  # noqa: F811
    """An absorbed card bills 0 at the real door. A bound org whose slug is
    not the Console's slug refuses the step, and the 0-second record frees
    the hold at once."""
    real_console.card("absorbed", "0")
    out = await cr.compute_run("print(1)", [real_console.keep(ROWS)])
    assert isinstance(out, dict)
    assert [Decimal(r.billed_credits) for r in real_console.usage()] == [Decimal(0)]
    real_console.state["slug"] = "not-the-console-slug"
    out = await cr.compute_run("print(1)", [real_console.keep(ROWS)])
    assert out == sm.BLOCKED_TEXT and len(box["calls"]) == 1
    rows = real_console.usage()
    assert len(rows) == 2 and int(rows[1].quantity) == 0
    assert real_console.holds() == 0


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """The R8 half must run in CI with no skip (CIV-33c-2)."""
    assert "tests/unit/test_sandbox_metering.py" in r8_lists.must_run()
