"""The chat budgets against the window that the Router really serves (task 5883).

Owner decision, 2026-12-10: "Size the chat for Sonnet 5.5 and ensure that we
have the full token context." Measured on production that day: the Router
served ``tier-balanced`` from a Claude Sonnet 5.5 chain with a 1,000,000-token
window, while ``acb_llm.model_limits.get_limits`` resolved the alias through
the stale ``client._TIER_MODEL`` to ``deepseek/deepseek-chat`` at 131,072. So
the chat history, the ``/v1`` fit and the browser ring all used about a
seventh of the window.

Hermetic. The fetch is replaced, so no test makes an HTTP call or starts a
real refresh. The Router's SQL has its own R8 suite,
``test_router_tier_windows_r8.py``.

Mutations this file catches (R7):

* ``get_limits`` ignores the Router's table with routing on, or reads it with
  routing off -> ``TestGetLimitsWithRouting``;
* a failed refresh drops the last good table -> ``test_a_failed_refresh_keeps_the_last_good_table``;
* the cold path logs on each call -> ``test_the_cold_path_logs_once``;
* the history ceiling caps a 1M Claude tier at 96K, or lifts ``tier-fast``
  -> ``TestTheHistoryCeiling``;
* a count cap cuts a 300-message thread -> ``TestALongThreadReachesTheModel``;
* the binary search keeps another set of turns than the old drop
  -> ``TestTheDropSearchIsExact``;
* the static fallback overrides a Router window in the ring map
  -> ``TestTheRingMap``;
* the Console door's credential dispatch -> ``TestTheConsoleDoorCredential``.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from acb_llm import model_limits as ml

_ONE_M = 1_000_000

_PROD_TABLE: dict[str, dict[str, Any]] = {
    "tier-balanced": {"context_window": _ONE_M, "max_output": 128_000,
                      "models": ["anthropic/claude-sonnet-5-5"], "partial": False},
    "tier-powerful": {"context_window": _ONE_M, "max_output": 128_000,
                      "models": ["anthropic/claude-opus-5-5"], "partial": False},
    "tier-code": {"context_window": _ONE_M, "max_output": 128_000,
                  "models": ["anthropic/claude-opus-5-5"], "partial": False},
    "tier-fast": {"context_window": _ONE_M, "max_output": 128_000,
                  "models": ["anthropic/claude-haiku-5-5"], "partial": False},
}


@pytest.fixture(autouse=True)
def _clean_table(monkeypatch):
    """Each test starts cold, with no real fetch and no thread."""
    ml.reset_router_tiers()
    monkeypatch.setattr(ml, "_router_fetch", lambda _timeout: pytest.fail("no fetch expected"))
    yield
    _end_refresh_thread()
    ml.reset_router_tiers()


def _end_refresh_thread() -> None:
    """Stop the refresh thread and wait for its end (task 7302). The stop only
    sets an event. A thread that still reads makes the next start return False."""
    thread = ml._refresh_thread
    ml.stop_router_tier_refresh()
    if thread is not None:
        thread.join(5)
        assert not thread.is_alive(), "the refresh thread did not end in 5 seconds"


def _routing(monkeypatch, on: bool) -> None:
    import acb_llm.routed as routed

    monkeypatch.setattr(routed, "routing_is_on", lambda: on)


def _load(monkeypatch, table: dict[str, dict[str, Any]]) -> None:
    monkeypatch.setattr(ml, "_router_fetch", lambda _timeout: table)
    assert ml.refresh_router_tiers() is True


class TestGetLimitsWithRouting:
    def test_the_router_value_wins_for_a_tier(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        limits = ml.get_limits("tier-balanced")

        assert limits.context_window == _ONE_M
        assert limits.max_output == 128_000
        assert limits.context_source == "router"
        assert limits.max_output_source == "router"

    @pytest.mark.parametrize("alias", ["tier2-sonnet", "tier2", "tier-balanced"])
    def test_a_wire_id_and_a_legacy_id_read_the_tier_row(self, monkeypatch, alias):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        assert ml.get_limits(alias).context_window == _ONE_M

    def test_a_tier_that_only_the_router_knows_reads_its_row(self, monkeypatch):
        """``tier-code`` is not in ``client._TIER_ALIAS_MAP``, so the old path
        answered the 128,000 default."""
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        assert ml.get_limits("tier-code").context_window == _ONE_M

    def test_routing_off_takes_the_old_path(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)
        _routing(monkeypatch, False)

        assert ml.get_limits("tier-balanced").context_source != "router"

    def test_an_unknown_tier_takes_the_old_path(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, {"tier-balanced": _PROD_TABLE["tier-balanced"]})

        limits = ml.get_limits("tier-vision")

        assert limits.context_source != "router"

    def test_a_concrete_model_takes_the_old_path(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        assert ml.get_limits("deepseek/deepseek-v4-pro").context_source != "router"

    def test_an_env_override_still_beats_the_router(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)
        monkeypatch.setenv("ACB_LIMITS__TIER_BALANCED__CONTEXT_WINDOW", "700000")

        limits = ml.get_limits("tier-balanced")

        assert (limits.context_window, limits.context_source) == (700_000, "env")
        assert (limits.max_output, limits.max_output_source) == (128_000, "router")

    def test_a_row_with_no_output_keeps_the_default_output(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, {"tier-balanced": {"context_window": 400_000, "max_output": None}})

        limits = ml.get_limits("tier-balanced")

        assert limits.context_window == 400_000
        assert limits.max_output_source == "default"


class TestTheRefresh:
    def test_the_cold_path_logs_once(self, monkeypatch):
        _routing(monkeypatch, True)
        seen: list[str] = []
        monkeypatch.setattr(ml._log, "info", lambda event, **_kw: seen.append(event))

        first = ml.get_limits("tier-balanced")
        ml.get_limits("tier-balanced")

        assert first.context_source != "router"
        assert seen.count("model_limits.router_tiers_cold") == 1

    def test_a_failed_refresh_keeps_the_last_good_table(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        def _down(_timeout: float) -> dict:
            raise ConnectionError("console down")

        monkeypatch.setattr(ml, "_router_fetch", _down)

        assert ml.refresh_router_tiers() is False
        assert ml.get_limits("tier-balanced").context_window == _ONE_M

    def test_a_bad_body_keeps_the_last_good_table(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)
        monkeypatch.setattr(ml, "_router_fetch", lambda _timeout: ["not", "a", "map"])

        assert ml.refresh_router_tiers() is False
        assert ml.get_limits("tier-code").context_source == "router"

    def test_an_empty_table_keeps_the_last_good_table(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)
        monkeypatch.setattr(ml, "_router_fetch", lambda _timeout: {})

        assert ml.refresh_router_tiers() is False
        assert ml.get_limits("tier-balanced").context_window == _ONE_M

    def test_an_empty_first_table_stays_cold(self, monkeypatch):
        """Cold, so the thread tries again in 30 seconds and not in 5 minutes."""
        _routing(monkeypatch, True)
        monkeypatch.setattr(ml, "_router_fetch", lambda _timeout: {})

        assert ml.refresh_router_tiers() is False
        assert ml._router_tiers is None

    @pytest.mark.parametrize(
        ("known", "expected"),
        [({"max_input_tokens": 300_000}, 300_000), (None, 128_000), ({"max_input_tokens": 2 * _ONE_M}, _ONE_M)],
    )
    def test_a_chain_model_with_no_profile_joins_the_minimum(self, monkeypatch, known, expected):
        """litellm's window when it knows the model, else 128,000. The least
        one wins, so a model with a larger window changes nothing."""
        _routing(monkeypatch, True)
        monkeypatch.setattr(ml, "_litellm_info", lambda _m: known)
        seen: list[dict[str, Any]] = []
        monkeypatch.setattr(ml._log, "warning", lambda event, **kw: seen.append({"event": event, **kw}))
        row = {"context_window": _ONE_M, "max_output": 128_000, "partial": True,
               "models": ["anthropic/claude-sonnet-5-5", "x/new"], "unprofiled": ["x/new"]}
        _load(monkeypatch, {"tier-balanced": row})
        _load(monkeypatch, {"tier-balanced": row})

        assert ml.get_limits("tier-balanced").context_window == expected
        partial = [s for s in seen if s["event"] == "model_limits.router_tier_partial"]
        assert [p["model"] for p in partial] == ["x/new"]  # once, with the model id

    def test_a_load_logs_the_windows_only_when_they_change(self, monkeypatch):
        seen: list[str] = []
        monkeypatch.setattr(ml._log, "info", lambda event, **_kw: seen.append(event))
        monkeypatch.setattr(ml, "_router_fetch", lambda _timeout: _PROD_TABLE)

        ml.refresh_router_tiers()
        ml.refresh_router_tiers()

        assert seen.count("model_limits.router_tiers_loaded") == 1

    def test_warm_and_start_do_nothing_with_routing_off(self, monkeypatch):
        _routing(monkeypatch, False)

        assert ml.warm_router_tiers() is False
        assert ml.start_router_tier_refresh() is False

    def test_the_refresh_thread_loads_the_table(self, monkeypatch):
        import threading

        _routing(monkeypatch, True)
        loaded = threading.Event()

        def _fetch(_timeout: float) -> dict:
            loaded.set()
            return _PROD_TABLE

        monkeypatch.setattr(ml, "_router_fetch", _fetch)

        assert ml.start_router_tier_refresh(interval=3600) is True
        assert loaded.wait(5)
        assert ml.start_router_tier_refresh(interval=3600) is False  # once per process
        ml.stop_router_tier_refresh()
        for _ in range(50):
            if ml.router_tier_table():
                break
            threading.Event().wait(0.02)
        assert ml.router_tier_table()["tier-balanced"].context_window == _ONE_M

    def test_the_thread_retries_soon_while_no_table_exists(self, monkeypatch):
        """A release restarts the gateway and the Console together, so the
        first read may fail. The next one comes soon, not after 5 minutes."""
        import threading

        _routing(monkeypatch, True)
        calls: list[int] = []
        loaded = threading.Event()

        def _fetch(_timeout: float) -> dict:
            calls.append(1)
            if len(calls) < 3:
                raise ConnectionError("console restarting")
            loaded.set()
            return _PROD_TABLE

        monkeypatch.setattr(ml, "_router_fetch", _fetch)
        monkeypatch.setattr(ml, "ROUTER_COLD_RETRY_SECONDS", 0.01)

        assert ml.start_router_tier_refresh(interval=3600) is True
        assert loaded.wait(5)
        ml.stop_router_tier_refresh()
        assert len(calls) == 3

    def test_the_clean_up_waits_for_a_thread_that_still_reads(self, monkeypatch):
        """Task 7302: without the wait, the next test can start no thread."""
        import threading

        _routing(monkeypatch, True)
        reads = threading.Event()

        def _slow(_timeout: float) -> dict:
            reads.set()
            threading.Event().wait(0.3)
            return _PROD_TABLE

        monkeypatch.setattr(ml, "_router_fetch", _slow)
        assert ml.start_router_tier_refresh(interval=3600) is True
        assert reads.wait(5)

        _end_refresh_thread()

        assert ml.start_router_tier_refresh(interval=3600) is True

    def test_the_lifespan_starts_the_thread_even_when_the_warm_fails(self):
        """Fence (R7): the gateway lifespan warms the table and starts the
        refresh thread, in two separate ``try`` blocks. In one block, a warm
        that times out would skip the thread, and the box would keep the old
        limits until the next restart."""
        import ast
        from pathlib import Path

        import gateway.main as main_mod

        tree = ast.parse(Path(main_mod.__file__).read_text(encoding="utf-8"))
        lifespan = next(
            n for n in ast.walk(tree)
            if isinstance(n, ast.AsyncFunctionDef) and n.name == "lifespan"
        )
        yields = [n.lineno for n in ast.walk(lifespan) if isinstance(n, ast.Yield)]

        def _tries(name: str) -> list[ast.Try]:
            return [
                t for t in ast.walk(lifespan)
                if isinstance(t, ast.Try) and t.lineno < min(yields)
                and any(isinstance(x, (ast.Name, ast.Attribute)) and
                        (getattr(x, "id", None) or getattr(x, "attr", None)) == name
                        for x in ast.walk(t))
            ]

        warm, start = _tries("warm_router_tiers"), _tries("start_router_tier_refresh")
        assert warm, "the lifespan must warm the Router table"
        assert start, "the lifespan must start the refresh thread"
        assert not (set(map(id, warm)) & set(map(id, start)))

    def test_the_chat_floor_is_the_least_window(self, monkeypatch):
        _routing(monkeypatch, True)
        table = dict(_PROD_TABLE)
        table["tier-fast"] = {"context_window": 200_000, "max_output": 64_000}
        _load(monkeypatch, table)

        assert ml.router_chat_floor() == 200_000

    def test_no_floor_before_the_router_answers(self, monkeypatch):
        _routing(monkeypatch, True)

        assert ml.router_chat_floor() is None


class TestTheHistoryCeiling:
    @pytest.fixture
    def ex(self, monkeypatch):
        import orchestrator.executor as executor

        monkeypatch.setattr(
            executor, "_HISTORY_MAX_TOKENS_BY_TIER",
            dict(executor._HISTORY_MAX_TOKENS_BY_TIER_DEFAULT),
        )
        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS", 96_000)
        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS_IS_SET", False)
        monkeypatch.setattr(
            ml, "get_limits", lambda _m: ml.ModelLimits(_ONE_M, 128_000, "router", "router"),
        )
        return executor

    @pytest.mark.parametrize("model", ["tier-balanced", "tier2-sonnet", "tier-powerful", "tier-code"])
    def test_a_claude_tier_takes_half_the_window(self, ex, model):
        assert ex._history_max_tokens(model) == 500_000
        assert ex._history_char_budget(model) == 500_000 * 4

    def test_tier_fast_keeps_the_global_ceiling(self, ex):
        """Haiku 5.5 bills each input token at 5x above 100K tokens."""
        assert ex._history_max_tokens("tier-fast") == ex._HISTORY_MAX_TOKENS
        assert ex._history_char_budget("tier-fast") == ex._HISTORY_MAX_TOKENS * 4

    def test_a_concrete_model_keeps_the_global_ceiling(self, ex):
        assert ex._history_max_tokens("anthropic/claude-sonnet-5-5") == ex._HISTORY_MAX_TOKENS

    def test_the_native_cap_follows_the_tier(self, ex, monkeypatch):
        import acb_llm.context as ctx

        monkeypatch.setattr(ex, "_reserved_output_tokens", lambda _m: 32_000)
        monkeypatch.setattr(ctx, "context_window_for", lambda _m: _ONE_M)

        assert ex._native_history_cap("tier-balanced") == 500_000
        assert ex._native_history_cap("tier-fast") == ex._HISTORY_MAX_TOKENS

    @pytest.mark.parametrize(
        ("brake", "balanced", "fast"),
        [(60_000, 60_000, 60_000), (200_000, 200_000, 200_000), (900_000, 500_000, 900_000)],
    )
    def test_an_explicit_history_max_tokens_is_the_brake_of_every_tier(
        self, ex, monkeypatch, brake, balanced, fast,
    ):
        """One env value stops the spend of every tier: no tier takes more
        than it, and a tier with a smaller ceiling keeps its own."""
        monkeypatch.setattr(ex, "_HISTORY_MAX_TOKENS", brake)
        monkeypatch.setattr(ex, "_HISTORY_MAX_TOKENS_IS_SET", True)

        assert ex._history_max_tokens("tier-balanced") == balanced
        assert ex._history_max_tokens("tier-powerful") == balanced
        assert ex._history_max_tokens("tier-fast") == fast

    @pytest.mark.parametrize(
        ("value", "expected"), [(None, (96_000, False)), ("", (96_000, False)), ("70000", (70_000, True))],
    )
    def test_only_a_set_env_value_is_the_brake(self, value, expected):
        """The two globals as a new process reads them."""
        import os
        import subprocess
        import sys

        env = {k: v for k, v in os.environ.items() if k != "HISTORY_MAX_TOKENS"}
        if value is not None:
            env["HISTORY_MAX_TOKENS"] = value
        out = subprocess.run(
            [sys.executable, "-c",
             "import orchestrator.executor as e;"
             "print('GOT', e._HISTORY_MAX_TOKENS, e._HISTORY_MAX_TOKENS_IS_SET)"],
            env=env, capture_output=True, text=True, timeout=120, check=True,
        ).stdout
        assert f"GOT {expected[0]} {expected[1]}" in out

    def test_the_env_map_parses_and_skips_a_bad_entry(self):
        import orchestrator.executor as executor

        parsed = executor._parse_tier_ceilings("tier-x:1000, bad ,tier-y:abc,tier-z:0")

        assert parsed == {"tier-x": 1000}

    def test_an_empty_env_takes_the_default_map(self):
        import orchestrator.executor as executor

        assert executor._parse_tier_ceilings("") == executor._HISTORY_MAX_TOKENS_BY_TIER_DEFAULT
        assert executor._parse_tier_ceilings(None)["tier-balanced"] == 500_000


def _thread(n: int, chars: int) -> list[dict[str, str]]:
    return [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}-" + ("x" * chars)}
        for i in range(n)
    ]


class TestALongThreadReachesTheModel:
    """300 messages and about 300,000 tokens must reach the model whole."""

    def test_the_string_path_keeps_every_message(self, monkeypatch):
        import orchestrator.executor as executor

        monkeypatch.setattr(
            executor, "_HISTORY_MAX_TOKENS_BY_TIER",
            dict(executor._HISTORY_MAX_TOKENS_BY_TIER_DEFAULT),
        )
        monkeypatch.setattr(
            ml, "get_limits", lambda _m: ml.ModelLimits(_ONE_M, 128_000, "router", "router"),
        )
        history = _thread(300, 4_000)  # 300 x ~1,000 tokens

        out = executor._render_history_block(history, "the next question", "tier-balanced")

        for i in (0, 1, 150, 299):
            assert f"m{i}-" in out
        assert out.count("\n") == 299

    def test_the_assembler_keeps_every_turn(self, monkeypatch):
        import acb_llm.context as ctx

        monkeypatch.setattr(ctx, "context_window_for", lambda _m: _ONE_M)
        monkeypatch.setattr(
            ctx, "count_message_tokens",
            lambda msgs, _m="": sum(len(str(m.get("content") or "")) // 4 + 8 for m in msgs),
        )
        history = _thread(300, 4_000)

        out = ctx.assemble_run_context(
            history=history, current_message="the next question",
            model="tier-balanced", max_output_tokens=32_000,
        )

        assert len(out) == 301
        assert ctx.last_fit_stats.get() == {"dropped_turns": 0, "char_truncated": False}

    def test_the_turn_bound_is_one_thousand(self):
        import acb_llm.context as ctx
        import orchestrator.executor as executor

        assert ctx.MAX_HISTORY_TURNS == 1000
        assert executor._HISTORY_MAX_MESSAGES == ctx.MAX_HISTORY_TURNS


class TestABatchRunHasATokenBudget:
    """A top-level batch run (WhatsApp, a workflow, ``/agent/run``) binds no
    model. The assembler fits nothing without one, so 1,000 turns of any
    size reached the model."""

    def _run(self, monkeypatch, *, agent_model: str | None = None) -> list[Any]:
        import acb_llm
        import orchestrator.executor as executor

        seen: list[Any] = []

        class _Agent:
            default_options = {"model": agent_model} if agent_model else {}

            async def run(self, run_input: Any) -> Any:
                seen.append(run_input)

                class _R:
                    text = "ok"

                return _R()

        monkeypatch.setattr(acb_llm, "count_message_tokens", _count)
        monkeypatch.setattr("acb_llm.context.count_message_tokens", _count)
        monkeypatch.setattr("acb_llm.context.context_window_for", lambda _m: _ONE_M)
        monkeypatch.setattr(
            executor, "_HISTORY_MAX_TOKENS_BY_TIER", {"tier-balanced": 20_000, "tier-fast": 5_000})
        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS_IS_SET", False)
        assert executor._active_run_model.get() is None, "a batch run binds no model"
        payload = {"message": "now", "messages": _thread(200, 4_000),
                   "system_context": "the persona block"}
        asyncio.run(executor._run_with_maf_agent(
            [_Agent()], agent_name="orchestrator", run_id="r1", thread_id="t1",
            event_payload=payload, integrations={}))
        (run_input,) = seen
        return run_input

    @pytest.mark.parametrize(
        ("agent_model", "ceiling"), [(None, 20_000), ("tier-balanced", 20_000), ("tier-fast", 5_000)],
    )
    def test_the_history_takes_the_ceiling_of_the_tier(self, monkeypatch, agent_model, ceiling):
        run_input = self._run(monkeypatch, agent_model=agent_model)

        turns = [{"content": m.text} for m in run_input[1:-1]]
        assert 0 < _count(turns) <= ceiling
        assert len(turns) < 200
        assert run_input[-1].text == "now"
        assert run_input[-2].text.startswith("m199-"), "the oldest turns go first"

    def test_the_context_block_is_never_the_turn_that_drops(self, monkeypatch):
        run_input = self._run(monkeypatch)

        assert str(run_input[0].role) == "system"
        assert "the persona block" in run_input[0].text


def _count(msgs: list[dict[str, Any]], _model: str = "") -> int:
    return sum(len(str(m.get("content") or "")) // 4 + 8 for m in msgs)


class TestTheDropSearchIsExact:
    """The binary search keeps exactly the turns that the old drop kept."""

    @pytest.mark.parametrize("budget", [1_500, 5_000, 20_000, 60_000])
    def test_the_assembler_drops_what_the_linear_drop_dropped(self, monkeypatch, budget):
        import random

        import acb_llm.context as ctx

        rng = random.Random(budget)
        history = [
            {"role": "user" if i % 2 == 0 else "assistant",
             "content": "y" * rng.randint(10, 4_000)}
            for i in range(120)
        ]
        system = {"role": "system", "content": "persona"}
        current = {"role": "user", "content": "now"}
        window = budget + 1_000 + 512
        monkeypatch.setattr(ctx, "context_window_for", lambda _m: window)
        monkeypatch.setattr(ctx, "count_message_tokens", _count)
        monkeypatch.setattr(ctx, "fit_messages_to_context", lambda m, *_a, **_k: (m, False))

        turns = list(history)
        linear = 0
        while turns and _count([system, *turns, current]) > budget:
            turns.pop(0)
            linear += 1

        ctx.assemble_run_context(
            system_context="persona", history=history, current_message="now",
            model="tier-balanced", max_output_tokens=1_000,
        )

        assert ctx.last_fit_stats.get()["dropped_turns"] == linear

    @pytest.mark.parametrize("cap", [500, 4_000, 30_000])
    def test_the_structured_cap_keeps_what_the_linear_drop_kept(self, monkeypatch, cap):
        import random

        import acb_llm
        import orchestrator.executor as executor

        rng = random.Random(cap)
        turns = [
            {"role": "user" if i % 2 == 0 else "assistant",
             "content": "z" * rng.randint(10, 3_000)}
            for i in range(80)
        ]
        turns.append({"role": "user", "content": "now"})
        monkeypatch.setattr(acb_llm, "count_message_tokens", _count)
        monkeypatch.setattr(executor, "_history_max_tokens", lambda _m: cap)

        history = list(turns[:-1])
        while len(history) > 1 and _count(history) > cap:
            history.pop(0)

        out = executor._cap_structured_history(turns, "tier-balanced", has_current=True)

        assert out[-1] == turns[-1]
        if _count(history) <= cap:
            assert out[:-1] == history
        else:  # one turn left, and it was trimmed
            assert len(out) == 2


class TestTheRingMath:
    """The browser compacts at 80 percent of the ring, so the ring may not
    pass the window whose 80 percent is the server's history ceiling."""

    @pytest.fixture(autouse=True)
    def _ceilings(self, monkeypatch):
        import orchestrator.executor as executor

        monkeypatch.setattr(
            executor, "_HISTORY_MAX_TOKENS_BY_TIER",
            dict(executor._HISTORY_MAX_TOKENS_BY_TIER_DEFAULT),
        )
        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS", 96_000)
        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS_IS_SET", False)

    @pytest.mark.parametrize(
        ("model", "window", "ring"),
        [
            ("tier-balanced", _ONE_M, 625_000),
            ("tier2-sonnet", _ONE_M, 625_000),
            ("tier-fast", _ONE_M, 120_000),
            ("tier-balanced", 200_000, 200_000),  # the window is the smaller
        ],
    )
    def test_the_ring_is_the_smaller_of_the_window_and_the_ceiling(self, model, window, ring):
        import orchestrator.executor as executor

        assert executor.ring_window(model, window) == ring

    @pytest.mark.parametrize("ceiling", [1, 3, 7, 95_999, 96_000, 499_999, 500_000])
    def test_80_percent_of_the_ring_never_falls_below_the_ceiling(self, monkeypatch, ceiling):
        """``ceil(ceiling / 0.8)``, and not one token more."""
        import orchestrator.executor as executor

        monkeypatch.setattr(executor, "_history_max_tokens", lambda _m: ceiling)

        ring = executor.ring_window("any", 10**9)

        assert ring * 4 >= ceiling * 5 > (ring - 1) * 4

    def test_auto_takes_the_ceiling_of_the_default_tier_never_of_tier_fast(self, monkeypatch):
        import orchestrator.executor as executor

        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        assert executor.auto_ring_window() == 625_000

    def test_auto_takes_the_least_window_when_it_is_smaller(self, monkeypatch):
        import orchestrator.executor as executor

        _routing(monkeypatch, True)
        _load(monkeypatch, {**_PROD_TABLE, "tier-powerful": {"context_window": 200_000}})

        assert executor.auto_ring_window() == 200_000


class TestTheRingMap:
    @pytest.fixture(autouse=True)
    def _ceilings(self, monkeypatch):
        import orchestrator.executor as executor

        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS", 96_000)
        monkeypatch.setattr(executor, "_HISTORY_MAX_TOKENS_IS_SET", False)
        monkeypatch.setattr(
            executor, "_HISTORY_MAX_TOKENS_BY_TIER",
            dict(executor._HISTORY_MAX_TOKENS_BY_TIER_DEFAULT),
        )

    def _windows(self) -> dict[str, int]:
        from gateway.routes import settings as settings_routes

        return asyncio.run(settings_routes.get_context_windows(_user=None))

    def test_the_router_window_beats_the_static_fallback(self, monkeypatch):
        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)

        out = self._windows()

        # The static table says 200,000. 625,000 is the ring whose 80 percent
        # is the 500,000-token history ceiling of the tier.
        assert out["tier2-sonnet"] == 625_000
        assert out["tier3-opus"] == 625_000
        assert out["tier-balanced"] == 625_000
        assert out["tier-code"] == 625_000
        assert out["auto"] == 625_000
        assert out["tier-fast"] == 120_000  # its ceiling is 96,000

    def test_routing_off_keeps_the_old_map(self, monkeypatch):
        _routing(monkeypatch, False)

        out = self._windows()

        assert out["tier2-sonnet"] == ml.FALLBACK_CONTEXT_WINDOWS["tier2-sonnet"]
        assert "auto" not in out


class TestTheCoveredAgentEntry:
    def test_a_covered_entry_gets_the_floor(self, monkeypatch):
        from gateway.routes import agent as agent_routes

        _routing(monkeypatch, True)
        _load(monkeypatch, _PROD_TABLE)
        agents = [{"name": "orchestrator", "tier_routed": True}, {"name": "x", "tier_routed": False}]

        agent_routes._stamp_ring_window(agents)

        # Never 120,000: a covered run keys its history on the default tier.
        assert agents[0]["context_window"] == 625_000
        assert "context_window" not in agents[1]

    def test_no_field_before_the_router_answers(self, monkeypatch):
        from gateway.routes import agent as agent_routes

        _routing(monkeypatch, True)
        agents = [{"name": "orchestrator", "tier_routed": True}]

        agent_routes._stamp_ring_window(agents)

        assert "context_window" not in agents[0]


class TestTheConsoleDoorCredential:
    """``auth.router_reader`` dispatches on the token's shape, with no member."""

    def test_no_token_is_401(self):
        from customer_console import auth
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as caught:
            auth.router_reader(request=None, authorization=None)
        assert caught.value.status_code == 401

    def test_a_deployment_key_goes_to_the_serve_check(self, monkeypatch):
        from customer_console import auth
        from customer_console.keys import ENV_DEPLOYMENT, mint_key

        token = mint_key(env=ENV_DEPLOYMENT).token
        seen: list[str | None] = []
        monkeypatch.setattr(
            auth, "_serve_read_dependency",
            lambda request, authorization: seen.append(authorization),
        )
        monkeypatch.setattr(
            auth, "_caller_from_key", lambda *_a, **_k: pytest.fail("the org arm ran"),
        )

        assert auth.router_reader(request=None, authorization=f"Bearer {token}") is None
        assert seen == [f"Bearer {token}"]

    def test_an_org_key_goes_to_the_org_arm_on_can_use_ai(self, monkeypatch):
        from customer_console import auth
        from customer_console.keys import mint_key
        from customer_console.lifecycle import capabilities_of

        token = mint_key().token
        gates: list[bool] = []
        monkeypatch.setattr(
            auth, "_serve_read_dependency", lambda *_a, **_k: pytest.fail("the serve arm ran"),
        )
        monkeypatch.setattr(
            auth, "_caller_from_key",
            lambda _authz, *, permits: gates.append(permits(capabilities_of("suspended"))),
        )

        auth.router_reader(request=None, authorization=f"Bearer {token}")

        assert gates == [False]  # a suspended org may not read: can_use_ai

    def test_the_door_is_registered_as_authenticating(self):
        from customer_console import auth

        assert auth.router_reader in auth.AUTHENTICATING_DEPENDENCIES
        assert auth.router_reader in auth.ORGANIZATION_KEY_DEPENDENCIES


class TestTheTenantClient:
    def test_the_client_drops_a_bad_row_and_keeps_a_good_one(self, monkeypatch):
        from acb_auth import console_resolve as cr

        async def _door(endpoint, payload, *, unavailable, key, timeout):
            assert endpoint == cr.TIER_WINDOWS_DOOR
            assert key == "cc_live_x"
            return 200, {"tiers": {
                "tier-balanced": {"context_window": _ONE_M, "max_output": 128_000,
                                  "models": ["anthropic/claude-sonnet-5-5", "x/new"],
                                  "partial": True, "unprofiled": ["x/new"]},
                "tier-old": {"context_window": 5, "models": []},
                "tier-bad": {"context_window": 0},
                "BAD TIER": {"context_window": 5},
            }}

        monkeypatch.setattr(cr, "router_credential", lambda: ("org", "cc_live_x"))
        monkeypatch.setattr(cr, "_post_deployment_door", _door)

        out = asyncio.run(cr.router_tier_windows_on_console(2.0))

        assert list(out) == ["tier-balanced", "tier-old"]
        assert out["tier-balanced"]["context_window"] == _ONE_M
        assert out["tier-balanced"]["unprofiled"] == ["x/new"]
        assert out["tier-old"]["unprofiled"] == []  # a Console that sends no list

    def test_an_unwired_box_raises(self, monkeypatch):
        from acb_auth import console_resolve as cr

        monkeypatch.setattr(cr, "router_credential", lambda: None)

        with pytest.raises(cr.ConsoleRouterUnavailable):
            asyncio.run(cr.router_tier_windows_on_console(2.0))

    def test_a_refusal_raises(self, monkeypatch):
        from acb_auth import console_resolve as cr

        async def _door(*_a, **_k):
            return 403, {"detail": "deployment key lacks the 'serve' capability"}

        monkeypatch.setattr(cr, "router_credential", lambda: ("deployment", "cc_depl_x"))
        monkeypatch.setattr(cr, "_post_deployment_door", _door)

        with pytest.raises(cr.ConsoleRouterUnavailable):
            asyncio.run(cr.router_tier_windows_on_console(2.0))


def test_logging_is_quiet_by_default(caplog):
    """A plain get_limits with routing off writes no router line."""
    with caplog.at_level(logging.INFO):
        ml.get_limits("tier-balanced")
    assert "router_tiers" not in caplog.text
