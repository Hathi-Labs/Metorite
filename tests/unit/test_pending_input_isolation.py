"""No unit test inherits a parked HITL card (task 5866).

``executor._pending_user_input`` is module-level. Nine tests of
``test_crm_agent.py`` and ``test_crm_answer_first.py`` left a card in it, and
``test_ask_user_hitl::test_handler_blocks_then_resolves`` and two cases of
``test_progress_notice`` then failed in pr-check (``resolve_user_input`` False)
when a worker ran them after one of those. The fence is the autouse fixture of
``conftest.py`` and the helper ``_pending_input.drop_all``.

Mutation: remove the ``drop_all`` calls of the fixture, and
``test_the_autouse_fixture_empties_the_registry_around_each_test`` goes red.
"""
from __future__ import annotations

import asyncio

from orchestrator import executor

from tests.unit import _pending_input


async def test_drop_all_removes_each_card_and_cancels_its_future() -> None:
    loop = asyncio.get_running_loop()
    fut_a, fut_b = loop.create_future(), loop.create_future()
    done = loop.create_future()
    done.set_result("answered")
    executor._pending_user_input.park("rid-a", fut_a, "thread-a")
    executor._pending_user_input.park("rid-b", fut_b, None)
    executor._pending_user_input.park("rid-done", done, "thread-a")
    assert _pending_input.drop_all() == 3
    assert not executor._pending_user_input
    assert executor._pending_user_input.owner_of("rid-a") is None
    assert fut_a.cancelled() and fut_b.cancelled()
    assert done.result() == "answered"
    assert _pending_input.drop_all() == 0


def test_drop_all_survives_a_future_of_a_closed_loop() -> None:
    loop = asyncio.new_event_loop()
    fut = loop.create_future()
    loop.close()
    executor._pending_user_input.park("rid-closed", fut, "thread-c")
    assert _pending_input.drop_all() == 1
    assert not executor._pending_user_input


def test_the_autouse_fixture_empties_the_registry_around_each_test() -> None:
    """The fixture of ``conftest.py`` is autouse and calls ``drop_all`` before
    and after the test. Read it from the source, so the fence does not depend
    on the order of two tests in one worker."""
    import ast
    from pathlib import Path

    tree = ast.parse(Path(__file__).with_name("conftest.py").read_text(encoding="utf-8"))
    fixture = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                   and n.name == "_no_parked_cards_between_tests")
    assert any("autouse" in ast.unparse(d) and "True" in ast.unparse(d)
               for d in fixture.decorator_list)
    calls = [n for n in ast.walk(fixture) if isinstance(n, ast.Call)
             and ast.unparse(n.func) == "_pending_input.drop_all"]
    yields = [n for n in ast.walk(fixture) if isinstance(n, ast.Yield)]
    assert len(calls) == 2 and len(yields) == 1
    assert calls[0].lineno < yields[0].lineno < calls[1].lineno



async def test_one_leaves_a_card_behind() -> None:
    """Half 1 of the live pair: park a card and clean nothing up, as the nine
    leaking tests did. The next test must not see it."""
    fut = asyncio.get_running_loop().create_future()
    executor._pending_user_input.park("rid-left-behind", fut, "thread-left")
    assert "rid-left-behind" in executor._pending_user_input


def test_two_starts_with_no_card_of_the_test_before() -> None:
    """Half 2: the card of ``test_one_leaves_a_card_behind`` is gone. The pair
    keeps its order in one worker (pytest runs a file in order). With xdist the
    two may land on different workers and this passes with nothing to prove, but
    with one process and no fixture it fails (the mutation of the header)."""
    assert "rid-left-behind" not in executor._pending_user_input
    assert not executor._pending_user_input
