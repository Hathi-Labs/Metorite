"""A person at zero credits reads the reason and who can help (task 7139)."""
from __future__ import annotations

import asyncio
import importlib

import pytest
from acb_common import brand
from acb_llm.routed import OUT_OF_CREDITS, RoutedRefusal
from acb_llm.run_errors import credits_refused

pytest.importorskip("fastapi")
from fastapi import HTTPException


class _RunError(Exception):
    """The shape of ``AgentRunError``: the failure is in ``original``."""

    def __init__(self, original):
        super().__init__("run failed")
        self.original = original


@pytest.fixture(autouse=True)
def _aroh(monkeypatch):
    monkeypatch.setattr(brand, "current_brand", lambda: brand.BRANDS["aroh"])


def test_metorite_keeps_its_answers(monkeypatch):
    monkeypatch.setattr(brand, "current_brand", lambda: brand.BRANDS["metorite"])
    assert not credits_refused(RoutedRefusal(402, "insufficient_credits"))


def test_it_finds_a_402_wherever_the_failure_hides():
    refusal = RoutedRefusal(402, "insufficient_credits")
    wrapped = RuntimeError("x")
    wrapped.__cause__ = refusal
    assert credits_refused(refusal)
    assert credits_refused(wrapped)
    assert credits_refused(_RunError(wrapped))
    assert credits_refused(HTTPException(402, detail={"reason": "insufficient_credits"}))
    assert credits_refused(HTTPException(402, detail=OUT_OF_CREDITS))


@pytest.mark.parametrize("other", [
    RoutedRefusal(403, "run_ceiling_exceeded"), RoutedRefusal(400, "402"),
    RuntimeError("402"), HTTPException(status_code=502),
    # A model vendor, or a connector of the customer, wants money. Not ours.
    HTTPException(status_code=402), HTTPException(402, detail="Insufficient Balance"),
])
def test_no_other_failure_reads_as_credits(other):
    assert not credits_refused(other)


@pytest.mark.parametrize(("module", "call"), [
    ("copilot", "_call_copilot"), ("modules", "_call_generator")])
def test_the_workflow_routes_say_the_reason(monkeypatch, module, call):
    import acb_llm

    async def _no(**kwargs):
        raise RoutedRefusal(402, "insufficient_credits")

    monkeypatch.setattr(acb_llm, "acompletion_with_fallback", _no)
    route = importlib.import_module(f"gateway.routes.workflows.{module}")
    with pytest.raises(HTTPException) as seen:
        asyncio.run(getattr(route, call)([]))
    assert (seen.value.status_code, seen.value.detail) == (402, OUT_OF_CREDITS)
