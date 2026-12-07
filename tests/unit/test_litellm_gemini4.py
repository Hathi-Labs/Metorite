"""MOD-G4 (task 5552): litellm names Gemini 4 as Gemini 3 or newer.

The fence for ``customer_console.litellm_gemini4``. It fails when, after
``apply()``, litellm's ``VertexGeminiConfig._is_gemini_3_or_newer`` misses
``gemini-4-hydrogen``. Then a tool turn on Gemini 4 loses its thought
signature, and the next model call fails with HTTP 400.
"""

from __future__ import annotations

import asyncio

import pytest
from customer_console import litellm_gemini4, router


def _old_check(model: str) -> bool:
    """litellm 1.103.x, word for word."""
    return "gemini-3" in model


@pytest.mark.parametrize(
    "model",
    [
        "gemini-4-hydrogen",
        "vertex_ai/gemini-4-hydrogen",
        "gemini/gemini-4-hydrogen",
        "gemini-4-argon",
        "gemini-3.1-pro-preview",
        "gemini-3.6-flash",
        "gemini-12-flash",
    ],
)
def test_the_widened_check_names_gemini_3_and_later(model: str) -> None:
    check = litellm_gemini4.widened(_old_check).__func__
    assert check(model) is True


@pytest.mark.parametrize(
    "model",
    [
        "gemini-2.5-flash",
        "vertex_ai/gemini-2.5-pro",
        "gemini-1.5-pro",
        "gemma-3-27b-it",
        "gpt-5",
        "",
    ],
)
def test_the_widened_check_leaves_older_models_alone(model: str) -> None:
    check = litellm_gemini4.widened(_old_check).__func__
    assert check(model) is False


def test_the_widened_check_keeps_what_the_old_check_names() -> None:
    check = litellm_gemini4.widened(lambda m: m == "custom-model").__func__
    assert check("custom-model") is True


def test_litellm_names_gemini_4_hydrogen_after_apply() -> None:
    from litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini import (
        VertexGeminiConfig,
    )

    outcome = litellm_gemini4.apply()
    assert outcome in {"native", "patched", "already"}
    for model in ("gemini-4-hydrogen", "vertex_ai/gemini-4-hydrogen", "gemini/gemini-4-hydrogen"):
        assert VertexGeminiConfig._is_gemini_3_or_newer(model) is True, model
        assert VertexGeminiConfig._forward_gemini_function_call_id(model) is True, model
    assert VertexGeminiConfig._is_gemini_3_or_newer("gemini-2.5-flash") is False
    # A second call changes nothing.
    assert litellm_gemini4.apply() in {"native", "already"}


def test_a_gemini_4_tool_call_carries_a_thought_signature_after_apply() -> None:
    """The part that Gemini refused: a functionCall part with no signature."""
    from litellm.litellm_core_utils.prompt_templates.factory import (
        convert_to_gemini_tool_call_invoke,
    )

    litellm_gemini4.apply()
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_abc",
                "type": "function",
                "function": {"name": "lookup", "arguments": '{"q": "x"}'},
            }
        ],
    }
    parts = convert_to_gemini_tool_call_invoke(message, model="gemini-4-hydrogen")
    assert parts and "thoughtSignature" in parts[0], parts


def test_the_router_applies_the_fix_before_each_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    monkeypatch.setattr(litellm_gemini4, "apply", lambda: calls.append(1) or "already")
    with pytest.raises(router.UnservableInvocation):
        asyncio.run(
            router._litellm_call(model="vertex_ai/gemini-4-hydrogen", invocation="no_such_verb")
        )
    assert calls == [1]


def test_apply_fails_open_when_litellm_moves_the_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review P3. A moved check costs one Gemini route, never every vendor."""

    def _moved() -> str:
        raise ImportError("litellm moved VertexGeminiConfig")

    monkeypatch.setattr(litellm_gemini4, "_state", {})
    monkeypatch.setattr(litellm_gemini4, "_widen", _moved)
    assert litellm_gemini4.apply() == "unavailable"
    # Once only: the next call does not try again, and does not raise.
    assert litellm_gemini4.apply() == "unavailable"
