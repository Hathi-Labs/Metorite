"""STL-6 (task 4686), ``one_assistant_context.md`` §11.5.6 step 2: the
unknown-name path. With seamless tools on, a call of a tool of an offered pack
that the run does not hold loads that pack. The next request holds the tool,
and a second call runs it.

Fence (R7) of the load condition in ``UnknownToolAnswer._rewrite``. It reads
``CHAT_TOOL_AUTOLOAD`` OR ``tool_packs.seamless_on(run.org)``. The org comes
from the bound ``PackRun``, never from request input (R5). Mutations, each red:

* drop ``_seamless(run)`` from the condition   -> test_seamless_loads_*
* read the flag as always on                   -> test_with_both_flags_off_nothing_loads
* read an org other than the run's own        -> test_seamless_for_another_org_does_not_load
* load for a result of the history             -> test_a_history_result_never_loads
* load a pack that the loader does not offer   -> test_a_pack_the_loader_does_not_offer_never_loads
* load into a copy of the tool list            -> test_a_copy_of_the_tool_list_never_takes_a_load
* ask the loader again for the same name       -> test_one_try_for_each_name

The helpers are those of ``test_unknown_tool_answer.py``. They drive the real
``LoadSkillTools``, so the run check, the caps and the record are the loader's
own. The ``seamless`` fixture is the one of ``test_seamless_tools.py``, set for
the org of these runs.

Run: ``uv run pytest tests/unit/test_unknown_name_load.py -q``.
"""
from __future__ import annotations

import dataclasses

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import tool_packs as tp
from acb_skills import unknown_tool as ut
from agent_framework import Content, Message

from tests.unit.test_unknown_tool_answer import (
    ORG,
    _all_tool_texts,
    _assert_wire_answers_order_no_retry,
    _builder,
    _flag,
    _loader,
    _pack_tool,
    _record,
    _run,
    _tool_texts,
)

#: The org of another tenant. Seamless on for it must not reach these runs.
OTHER_ORG = "0a0a0a0a-0000-4000-8000-0000000000f9"


@pytest.fixture
def seamless(monkeypatch):
    """Set ``SEAMLESS_TOOLS_ORGS``, as the fixture of ``test_seamless_tools.py``
    does, and keep ``CHAT_TOOL_AUTOLOAD`` off. The real reader reads the
    settings, so the test sets the field."""
    settings = get_settings()
    monkeypatch.setattr(settings, "held_card_writes_orgs", "", raising=False)
    _flag(monkeypatch, False)

    def _set(org: str) -> None:
        monkeypatch.setattr(settings, "seamless_tools_orgs", org, raising=False)

    _set("")
    return _set


def _call_twice(name: str) -> list[tuple]:
    return [("call", name, {"title": "t"}), ("call", name, {"title": "t"}), ("text", "done")]


@pytest.mark.parametrize("stream", [False, True], ids=["batch", "stream"])
async def test_seamless_loads_the_pack_and_the_second_call_runs(seamless, stream: bool) -> None:
    """With seamless on and ``CHAT_TOOL_AUTOLOAD`` off, create_task loads
    Projects. Mutation: drop ``_seamless(run)`` → nothing loads, the tool
    never runs → red."""
    seamless(ORG)
    assert ut.autoload_enabled() is False
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    client = await _run(_call_twice("create_task"), loader, stream=stream)
    assert loader.record.holds() == ("projects",)
    head = _tool_texts(client.wire[1])[0].split("\n\n", 1)[0]
    assert head == ("Not run on this call. The «projects» pack is loaded now, "
                    "so create_task is in your tools.")
    assert "create_task" not in client.tools[0]
    assert "create_task" in client.tools[1], "the request after the load holds the tool"
    assert ran == ["create_task:t"], "the second call ran the tool"
    assert not any("not found" in t.lower() for t in _all_tool_texts(client))
    _assert_wire_answers_order_no_retry(client, "create_task")


async def test_seamless_loads_a_pack_that_left(seamless) -> None:
    """Projects left the chat at the start of the turn (``PackRun.gone``).
    The loader offers it, so a call of its tool loads it again. Mutation:
    drop ``_seamless(run)`` → red."""
    seamless(ORG)
    ran: list[str] = []
    record = dataclasses.replace(_record(), gone=("projects",),
                                 gone_offered=frozenset({"projects"}))
    loader = tp.LoadSkillTools(offered=("projects",), run_key="key-hrd1", record=record,
                               build=_builder({"projects": [_pack_tool("create_task", ran)]}))
    client = await _run(_call_twice("create_task"), loader)
    assert record.gone == ("projects",)
    assert loader.record.holds() == ("projects",)
    assert "create_task" in client.tools[1]
    assert ran == ["create_task:t"]
    _assert_wire_answers_order_no_retry(client, "create_task")


async def test_with_both_flags_off_nothing_loads(seamless) -> None:
    """Mutation: read either flag as always on → Projects loads → red."""
    seamless("")
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    client = await _run(_call_twice("create_task"), loader)
    assert loader.record.holds() == ()
    assert ran == []
    assert _tool_texts(client.wire[1])[0] == ut.SUGGEST_LOAD.format(
        name="create_task", slug="projects")
    _assert_wire_answers_order_no_retry(client, "create_task")


async def test_seamless_for_another_org_does_not_load(seamless) -> None:
    """The flag names another tenant. The run's own org reads off. Mutation:
    read the flag for any org, or for a value of the request → red."""
    seamless(OTHER_ORG)
    loader = _loader(made={"projects": [_pack_tool("create_task", [])]})
    await _run(_call_twice("create_task"), loader)
    assert loader.record.org == ORG
    assert loader.record.holds() == ()


@pytest.mark.parametrize("copy_messages", [False, True], ids=["same", "copied"])
async def test_a_history_result_never_loads(seamless, copy_messages: bool) -> None:
    """A raw text of an earlier turn is not a call of this run. Mutation:
    load for each raw text → Projects loads → red."""
    seamless(ORG)
    loader = _loader(made={"projects": [_pack_tool("create_task", [])]})
    history = [
        Message("user", ["make a task"]),
        Message("assistant", [Content.from_function_call("old1", "create_task", arguments="{}")]),
        Message("tool", [Content.from_function_result(
            call_id="old1", result='Error: Requested function "create_task" not found.')]),
        Message("assistant", ["I could not make it."]),
    ]
    client = await _run([("call", "_own", {}), ("text", "done")], loader,
                        history=history, copy_messages=copy_messages)
    assert loader.record.holds() == ()
    want = ut.SUGGEST_LOAD.format(name="create_task", slug="projects")
    assert _tool_texts(client.wire[1]) == [want, "own"]


async def test_a_pack_the_loader_does_not_offer_never_loads(seamless) -> None:
    """Mutation: load the pack of any first-party tool → Projects loads → red."""
    seamless(ORG)
    ran: list[str] = []
    loader = _loader(offered=(), made={"projects": [_pack_tool("create_task", ran)]})
    client = await _run(_call_twice("create_task"), loader)
    assert loader.record.holds() == ()
    assert ran == []
    text = _tool_texts(client.wire[1])[0]
    assert "projects" not in text and "not found" not in text.lower()
    _assert_wire_answers_order_no_retry(client, "create_task")


async def test_a_copy_of_the_tool_list_never_takes_a_load(seamless) -> None:
    """A held chat sends each request a copy of the tool list. A load into
    the copy would vanish. Mutation: drop the identity check of
    ``_live_list`` → the loader is asked → red."""
    seamless(ORG)
    loader = _loader(made={"projects": [_pack_tool("create_task", [])]})
    client = await _run([("call", "create_task", {}), ("text", "done")], loader, withhold=True)
    assert loader.record.holds() == ()
    assert _tool_texts(client.wire[1])[-1] == ut.SUGGEST_LOAD.format(
        name="create_task", slug="projects")


async def test_one_try_for_each_name(seamless) -> None:
    """A refused load is not tried again in the run. Mutation: drop the
    ``_tried`` check → the build runs twice → red."""
    seamless(ORG)
    builds: list[str] = []

    async def build(slug, ctx, holds):
        builds.append(slug)

    loader = tp.LoadSkillTools(offered=("projects",), run_key="key-hrd1", record=_record(),
                               build=build)
    client = await _run([("call", "create_task", {}), ("call", "create_task", {}),
                         ("text", "done")], loader)
    assert builds == ["projects"]
    assert loader.record.holds() == ()
    texts = [t for t in _all_tool_texts(client) if t.startswith("Not run")]
    assert texts and all(t.startswith(ut.LOAD_FAILED.format(name="create_task", slug="projects"))
                         for t in texts)
    _assert_wire_answers_order_no_retry(client, "create_task")
