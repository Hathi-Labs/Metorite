"""AROH 4946: a SchemaTooLarge ends the chain as a 400, on every vendor.

R7 fence: these tests fail when ``walk_chain`` reads the error as a vendor
fault (a 5xx, a failover, or a refusal record).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from customer_console import main as console_main
from customer_console import router as router_mod
from customer_console import schema_budget
from customer_console.router import ResolvedTier, UpstreamFailed, walk_chain

BEDROCK = "bedrock/anthropic.claude-sonnet-4"
_DEEPSEEK = "deepseek/deepseek-chat"


def _steps(*models: str) -> list[ResolvedTier]:
    return [_tier(m) for m in models]


def _tier(model: str) -> ResolvedTier:
    import dataclasses

    fields = {f.name: f for f in dataclasses.fields(ResolvedTier)}
    kwargs: dict[str, Any] = {}
    for name, f in fields.items():
        if f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING:
            continue
        kwargs[name] = model if name == "model" else None
    return ResolvedTier(**kwargs)


class _Wrapped(Exception):
    """What litellm makes of the error for Bedrock: a 500 around the cause."""

    status_code = 500


def _bedrock_error() -> Exception:
    wrapped = _Wrapped("litellm.APIConnectionError: BedrockException")
    wrapped.__cause__ = schema_budget.SchemaTooLarge()
    return wrapped


def _run(models: tuple[str, ...], error: Exception):
    calls: list[str] = []
    seen: dict[str, list[Any]] = {"failover": [], "refusal": []}

    async def _attempt(step: ResolvedTier) -> None:
        calls.append(step.model)
        raise error

    with pytest.raises(UpstreamFailed) as failed:
        asyncio.run(
            walk_chain(
                _steps(*models),
                _attempt,
                on_failover=lambda *a: seen["failover"].append(a),
                on_refusal=lambda *a: seen["refusal"].append(a),
            )
        )
    return failed.value, calls, seen


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(schema_budget.SchemaTooLarge(), id="bare"),
        pytest.param(_bedrock_error(), id="bedrock-500-wrapper"),
    ],
)
def test_the_chain_stops_at_once_and_records_no_vendor_fault(error: Exception) -> None:
    failed, calls, seen = _run((BEDROCK, _DEEPSEEK), error)
    assert calls == [BEDROCK]
    assert seen == {"failover": [], "refusal": []}
    assert failed.status == 400


def test_the_route_answers_400_with_the_rule_text() -> None:
    failed, _, _ = _run((BEDROCK, _DEEPSEEK), _bedrock_error())
    refusal = console_main._upstream_refusal(failed)
    assert (refusal.status_code, refusal.detail) == (400, schema_budget.RULE)
    stream = console_main._stream_failure(failed)
    assert (stream.status_code, stream.detail) == (400, schema_budget.RULE)


def test_a_context_cycle_does_not_hang_and_a_plain_500_still_fails_over() -> None:
    a, b = _Wrapped("a"), _Wrapped("b")
    a.__context__, b.__context__ = b, a
    assert router_mod.find_schema_too_large(a) is None
    failed, calls, seen = _run((BEDROCK, _DEEPSEEK), a)
    assert calls == [BEDROCK, _DEEPSEEK]
    assert failed.status == 500
    assert len(seen["refusal"]) == 2


def test_a_rule_text_quotes_no_request() -> None:
    assert "$ref" in schema_budget.RULE
    assert str(schema_budget.SchemaTooLarge()) == schema_budget.RULE
