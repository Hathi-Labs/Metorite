"""A budget refusal ends the turn, with no further model call (task 6368).

Live eval, task 6364. The eval cap refused a model send with HTTP 402. The
batch path then labelled it ``unknown``, asked a second model for a recovery
line (``_llm_recovery`` through ``acb_llm.complete``), and started a
self-repair. The sibling sub-runs of the turn ran on for about 145 s.

The rule: a 402, a 403 ``run_ceiling_exceeded`` and a 403
``build_cap_exceeded`` are the class ``budget``. On that class nothing
retries, nothing asks a model, nothing repairs, and the turn stops.

Hermetic: no database, no network. The model sends are fakes.

Mutations this file catches (each one turns a test red):

* ``_classify_error`` drops the budget check -> ``test_each_budget_refusal_is_the_budget_class``;
* the batch clause drops its budget branch -> ``test_a_402_in_a_batch_run_makes_no_further_model_call``;
* ``_self_anneal`` drops its guard -> ``test_self_anneal_returns_at_once_on_a_budget_refusal``;
* the AgentLoadError clause repairs a budget refusal ->
  ``test_a_budget_refusal_in_the_load_clause_starts_no_repair``;
* ``attributed_openai`` drops the budget transport -> ``test_after_the_stop_no_send_leaves_the_process``;
* ``_fan_out`` waits for every branch -> ``test_a_budget_refusal_in_one_branch_cancels_its_siblings``;
* a retry that meets a 402 still repairs -> ``test_a_budget_refusal_on_a_retry_starts_no_repair``;
* ``call_agent_background`` shares the parent's turn ->
  ``test_a_background_run_stop_does_not_stop_its_parent`` and
  ``test_a_parent_stop_does_not_stop_a_background_run``.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
import pytest
from acb_llm import budget_stop
from acb_llm.run_errors import budget_code

ORG = "00000000-0000-0000-0000-00000000c402"

#: The body of the eval cap (``evals/one_assistant_measure/run.py``, ``cap_sends``).
EVAL_CAP_BODY = {"error": {"message": "the eval cap: USD 0.5000 counted",
                           "type": "eval_cap"}}


def _status_error(status: int, body: dict[str, Any]) -> Exception:
    """The OpenAI SDK error of a model send that got *status* and *body*."""
    import openai

    request = httpx.Request("POST", "http://127.0.0.1:8080/v1/chat/completions")
    response = httpx.Response(status, request=request, json=body)
    return openai.APIStatusError(f"Error code: {status} - {body}",
                                 response=response, body=body)


def _wrapped(exc: Exception) -> Exception:
    """*exc* inside agent_framework's ChatClientException, as a MAF run raises it."""
    from agent_framework.exceptions import ChatClientException

    return ChatClientException("service failed to complete the prompt", exc)


def _eval_cap() -> Exception:
    return _wrapped(_status_error(402, EVAL_CAP_BODY))


# -- The class ---------------------------------------------------------------


@pytest.mark.parametrize(("exc", "code"), [
    (_status_error(402, EVAL_CAP_BODY), "credits"),
    (_eval_cap(), "credits"),
    (_status_error(403, {"error": {"reason": "run_ceiling_exceeded"}}), "answer_cap"),
    (_wrapped(_status_error(403, {"detail": {"reason": "run_ceiling_exceeded"}})),
     "answer_cap"),
    (_status_error(403, {"error": {"reason": "build_cap_exceeded"}}), "credit_cap"),
])
def test_each_budget_refusal_is_the_budget_class(exc: Exception, code: str) -> None:
    from orchestrator.executor import _classify_error

    assert budget_code(exc) == code
    assert _classify_error(exc) == "budget"


@pytest.mark.parametrize("exc", [
    _status_error(403, {"error": {"reason": "forbidden"}}),
    _status_error(429, {"error": {"message": "slow down"}}),
    RuntimeError("boom"),
])
def test_other_failures_are_not_the_budget_class(exc: Exception) -> None:
    from orchestrator.executor import _classify_error

    assert budget_code(exc) is None
    assert _classify_error(exc) != "budget"


# -- The batch path ----------------------------------------------------------


class _Counts:
    """The model calls, the anneals and the repairs that a run made."""

    def __init__(self) -> None:
        self.complete = 0
        self.anneal = 0
        self.mutate = 0
        self.reply = "a recovery line from a second model"


@pytest.fixture
def counted(monkeypatch) -> _Counts:
    """``acb_llm.complete``, ``_self_anneal`` and ``attempt_self_mutation``,
    each counted. The anneal still runs for real, so its guard is tested."""
    import acb_llm
    from orchestrator import executor, mutation

    counts = _Counts()

    async def _complete(*_a: Any, **_k: Any) -> str:
        counts.complete += 1
        return counts.reply

    real_anneal = executor._self_anneal

    async def _anneal(**kwargs: Any) -> Any:
        counts.anneal += 1
        return await real_anneal(**kwargs)

    async def _mutate(**_k: Any) -> None:
        counts.mutate += 1

    monkeypatch.setattr(acb_llm, "complete", _complete)
    monkeypatch.setattr(executor, "_self_anneal", _anneal)
    monkeypatch.setattr(mutation, "attempt_self_mutation", _mutate)
    return counts


def _run_batch(monkeypatch, error: BaseException) -> Any:
    """Run the batch path of ``some-agent``, whose first step raises *error*.

    Returns the AgentRunError that the run raised."""
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator import executor

    async def _load(*_a: Any, **_k: Any):
        raise error

    monkeypatch.setattr(executor, "_load_agent_off_loop", _load)
    token = bind_tenant(ORG)
    try:
        with pytest.raises(executor.AgentRunError) as caught:
            asyncio.run(executor.run_agent(
                "some-agent", {"message": "x", "mode": "chat"}, run_id="run-402"))
    finally:
        release_tenant(token)
    return caught.value


def test_a_402_in_a_batch_run_makes_no_further_model_call(monkeypatch, counted) -> None:
    """The eval-cap 402 reaches the batch clause. No recovery call, no
    anneal, no repair, and the failure stays a failure with one line."""
    from acb_llm.routed import OUT_OF_CREDITS

    err = _run_batch(monkeypatch, _eval_cap())
    assert counted.complete == 0
    assert counted.anneal == 0
    assert counted.mutate == 0
    assert str(err) == OUT_OF_CREDITS
    assert budget_code(err.original) == "credits"


def test_an_answer_cap_in_a_batch_run_ends_with_the_stop_line(monkeypatch, counted) -> None:
    err = _run_batch(monkeypatch, _wrapped(
        _status_error(403, {"error": {"reason": "run_ceiling_exceeded"}})))
    assert (counted.complete, counted.anneal, counted.mutate) == (0, 0, 0)
    assert str(err).startswith("I stopped here because this answer reached its limit.")


def test_a_budget_refusal_in_the_load_clause_starts_no_repair(monkeypatch, counted) -> None:
    """A load error that carries a 402 never opens a repair PR."""
    from orchestrator import executor

    load_error = executor.AgentLoadError("agents.py exec failed")
    load_error.__cause__ = _eval_cap()
    _run_batch(monkeypatch, load_error)
    assert counted.mutate == 0
    assert counted.complete == 0


def test_another_failure_still_reaches_the_anneal(monkeypatch, counted) -> None:
    """The harness reaches the clause: a plain fault still anneals, asks the
    recovery model and repairs. The recovery answers blank, so the run fails."""
    counted.reply = ""
    _run_batch(monkeypatch, RuntimeError("boom"))
    assert counted.anneal == 1
    assert counted.complete == 1
    assert counted.mutate == 1


def test_a_budget_refusal_on_a_retry_starts_no_repair(monkeypatch, counted) -> None:
    """Review round 1, P1. The first error is a timeout, so the anneal
    retries. The retry meets the eval-cap 402. Then the loop stops after one
    retry, no model explains it, no repair starts, and the member reads the
    budget line, not the timeout."""
    from acb_llm.routed import OUT_OF_CREDITS
    from acb_skills import loader

    retries: list[str] = []

    def _load_again(*_a: Any, **_k: Any) -> Any:
        retries.append("retry")
        raise _eval_cap()

    monkeypatch.setattr(loader, "load_agent", _load_again)
    err = _run_batch(monkeypatch, TimeoutError("upstream timeout"))
    assert retries == ["retry"]
    assert counted.anneal == 1
    assert counted.complete == 0
    assert counted.mutate == 0
    assert str(err) == OUT_OF_CREDITS


def test_a_stopped_turn_in_the_load_clause_starts_no_repair(monkeypatch, counted) -> None:
    """A load error after a sibling stopped the turn opens no repair PR."""
    from orchestrator import executor

    async def go() -> None:
        tok = budget_stop.open_turn()
        try:
            budget_stop.note("credits")
            async def _load(*_a: Any, **_k: Any):
                raise executor.AgentLoadError("agents.py exec failed")

            monkeypatch.setattr(executor, "_load_agent_off_loop", _load)
            with pytest.raises(executor.AgentRunError):
                await executor.run_agent(
                    "some-agent", {"message": "x", "mode": "chat"}, run_id="run-402")
        finally:
            budget_stop.close_turn(tok)

    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(ORG)
    try:
        asyncio.run(go())
    finally:
        release_tenant(token)
    assert counted.mutate == 0


def test_self_anneal_returns_at_once_on_a_budget_refusal(counted) -> None:
    from orchestrator import executor

    out = asyncio.run(executor._self_anneal(
        agent_name="some-agent", run_id="run-402", thread_id="t", event_payload={},
        agent_dir=None, error=_eval_cap(), no_egress=False,
    ))
    assert out is None
    assert counted.complete == 0


# -- The turn ----------------------------------------------------------------


def test_a_note_in_a_child_task_stops_the_parent_turn() -> None:
    async def go() -> tuple[str | None, str | None]:
        tok = budget_stop.open_turn()
        try:
            async def child() -> None:
                inner = budget_stop.open_turn()  # a nested run joins
                assert inner.opened is False
                budget_stop.note(budget_code(_eval_cap()))

            await asyncio.create_task(child())
            return budget_stop.stopped(), None
        finally:
            budget_stop.close_turn(tok)

    stopped, _ = asyncio.run(go())
    assert stopped == "credits"


def test_a_closed_turn_does_not_stop_the_next_one() -> None:
    async def go() -> str | None:
        first = budget_stop.open_turn()
        budget_stop.note("credits")
        budget_stop.close_turn(first)
        second = budget_stop.open_turn()
        try:
            return budget_stop.stopped()
        finally:
            budget_stop.close_turn(second)

    assert asyncio.run(go()) is None


def test_a_note_with_no_turn_does_nothing() -> None:
    budget_stop.note("credits")
    assert budget_stop.stopped() is None


class _Inner(httpx.AsyncBaseTransport):
    """A transport that counts the sends that reach it."""

    def __init__(self) -> None:
        self.calls = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        return httpx.Response(200, request=request, json={
            "id": "c1", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok"}}],
        })


@pytest.mark.parametrize(("code", "status"), [
    ("credits", 402), ("answer_cap", 403), ("credit_cap", 403),
])
def test_after_the_stop_no_send_leaves_the_process(code: str, status: int) -> None:
    """Through the real OpenAI SDK, on the one agent client seam. Before the
    stop a send goes out. After it, the SDK raises the same budget code, and
    the inner transport saw nothing more."""
    import openai
    from acb_llm.attribution import attributed_openai

    client = attributed_openai(base_url="http://127.0.0.1:8080/v1", api_key="k")
    inner = _Inner()
    client._client._transport._inner._inner = inner

    async def send() -> Any:
        return await client.chat.completions.create(
            model="m", messages=[{"role": "user", "content": "hi"}])

    async def go() -> BaseException | None:
        tok = budget_stop.open_turn()
        try:
            await send()
            budget_stop.note(code)
            try:
                await send()
            except openai.APIStatusError as exc:
                return exc
            return None
        finally:
            budget_stop.close_turn(tok)

    exc = asyncio.run(go())
    assert inner.calls == 1
    assert exc is not None and exc.status_code == status
    assert budget_code(exc) == code


# -- The siblings ------------------------------------------------------------


def test_a_budget_refusal_in_one_branch_cancels_its_siblings() -> None:
    """One branch meets the 402. The others stop at once, not after their
    own clock, and their slots read as unfinished."""
    from acb_skills import agent_tools as at

    ended: list[str] = []

    async def refused() -> tuple[str, str]:
        await asyncio.sleep(0.01)
        at._note_budget(_eval_cap())
        return "a", "Sub-task failed: 402"

    async def slow(name: str) -> tuple[str, str]:
        try:
            await asyncio.sleep(30)
            return name, "done"
        finally:
            ended.append(name)

    async def go() -> list[Any]:
        tok = budget_stop.open_turn()
        try:
            return await at._fan_out([refused(), slow("b"), slow("c")], timeout=60)
        finally:
            budget_stop.close_turn(tok)

    started = time.monotonic()
    results = asyncio.run(go())
    assert time.monotonic() - started < 5
    assert results[0] == ("a", "Sub-task failed: 402")
    assert results[1] is at._UNFINISHED and results[2] is at._UNFINISHED
    assert sorted(ended) == ["b", "c"]


def test_a_fan_out_with_no_stop_still_waits_for_each_branch() -> None:
    from acb_skills import agent_tools as at

    async def quick(name: str, wait: float) -> tuple[str, str]:
        await asyncio.sleep(wait)
        return name, "done"

    async def go() -> list[Any]:
        tok = budget_stop.open_turn()
        try:
            return await at._fan_out([quick("a", 0.01), quick("b", 0.05)], timeout=5)
        finally:
            budget_stop.close_turn(tok)

    assert asyncio.run(go()) == [("a", "done"), ("b", "done")]


# -- A background run has its own turn --------------------------------------


def _background(monkeypatch, child: Any) -> None:
    """Patch ``run_agent`` so ``call_agent_background`` starts *child*."""
    from orchestrator import executor

    async def _fake_run_agent(*_a: Any, **_k: Any) -> dict[str, Any]:
        tok = budget_stop.open_turn()  # as the real run_agent does
        try:
            await child(tok)
        finally:
            budget_stop.close_turn(tok)
        return {"result": "ok"}

    monkeypatch.setattr(executor, "run_agent", _fake_run_agent)


def test_a_background_run_stop_does_not_stop_its_parent(monkeypatch) -> None:
    """Review round 1, P2. The background child has its own run and its own
    cap. Its answer cap leaves the parent's turn live."""
    from acb_skills import agent_tools as at

    seen: dict[str, Any] = {}

    async def child(tok: Any) -> None:
        seen["opened"] = tok.opened
        budget_stop.note("answer_cap")
        seen["child"] = budget_stop.stopped()

    _background(monkeypatch, child)

    async def go() -> str | None:
        tok = budget_stop.open_turn()
        try:
            await at.call_agent_background("some-agent", "do it")
            await asyncio.sleep(0.05)  # the detached task runs
            return budget_stop.stopped()
        finally:
            budget_stop.close_turn(tok)

    assert asyncio.run(go()) is None
    assert seen == {"opened": True, "child": "answer_cap"}


def test_a_parent_stop_does_not_stop_a_background_run(monkeypatch) -> None:
    from acb_skills import agent_tools as at

    seen: dict[str, Any] = {}
    gate = asyncio.Event

    async def go() -> str | None:
        parent_stopped = gate()

        async def child(_tok: Any) -> None:
            await parent_stopped.wait()
            seen["child"] = budget_stop.stopped()

        _background(monkeypatch, child)
        tok = budget_stop.open_turn()
        try:
            await at.call_agent_background("some-agent", "do it")
            budget_stop.note("answer_cap")
            parent_stopped.set()
            await asyncio.sleep(0.05)
            return budget_stop.stopped()
        finally:
            budget_stop.close_turn(tok)

    assert asyncio.run(go()) == "answer_cap"
    assert seen == {"child": None}


# -- The stream path ---------------------------------------------------------


def test_the_stream_path_never_falls_to_tier_2_on_a_budget_refusal() -> None:
    """Source fence: in the native stream clause, the budget check comes
    before the Tier 2 fallthrough, so a 402 is not sent again."""
    import inspect

    from orchestrator import executor

    src = inspect.getsource(executor.run_agent_stream)
    budget_at = src.index("_n_budget = budget_code(_nexc)")
    unavailable_at = src.index('if classify_run_error(_nexc) == "ai_unavailable":')
    fallthrough_at = src.index("Nothing emitted yet — fall through to Tier 2 batch.")
    assert budget_at < unavailable_at < fallthrough_at
    clause = src[budget_at:unavailable_at]
    # The clause stops the turn, ends with the budget code, and returns.
    assert "_budget_stop.note(_n_budget)" in clause
    assert "_answer_cap_end(" in clause
    assert "code=_n_budget" in clause
    assert clause.rstrip().endswith("return")
