"""Task 6983: the FIRST call of a tool whose pack the run does not hold runs.

Production, 2026-12-28: the member saw a red "1 failed" step before each good
one. The model called a tool of a pack that had just loaded, or that had left to
make room. MAF builds its tool map from the live list when it takes the calls of
a model answer, and a load after that does not count for them. HRD-1 and STL-6
loaded the pack at the NEXT request, so the first call always failed.

``unknown_tool.PackAutoload`` now loads the pack between the model's answer and
MAF's tool map. These tests drive a real MAF run through the one production hook,
``executor._unknown_tool_view``, and the real ``LoadSkillTools``.

Mutations, each red:

* drop ``PackAutoload`` from the view            -> test_the_first_call_runs
* put it last, not first, on the view            -> test_the_first_call_runs_in_a_held_chat
* read the offer without ``PackRun.left``        -> test_a_pack_that_left_mid_run_runs_on_the_first_call
* drop ``PackRun.expects``                       -> test_a_load_never_moves_out_a_pack_of_the_same_answer
* load for a close name                          -> test_a_close_name_never_runs
* read the flags as always on                    -> test_with_both_flags_off_nothing_loads
* let ``_offered_now`` name a pack of no offer    -> test_a_pack_that_is_not_offered_never_loads
* drop the check of ``load_skill_tools``         -> test_a_withheld_loader_loads_nothing
* drop ``_write_notes``                          -> test_the_model_reads_the_rules_and_the_member_does_not
* drop ``result_without_note``                   -> test_the_model_reads_the_rules_and_the_member_does_not
* ask the loader again after a refusal           -> test_a_refused_load_asks_the_loader_once
* keep a refusal that a sibling load caused      -> test_the_second_missing_pack_of_one_answer_runs_later
* write LOADED_FOR_CALL for a tool left out      -> test_a_pack_that_loads_without_the_tool_says_so
* drop ``_hold_back``                            -> test_a_wrong_argument_name_never_runs_on_the_default_target
* drop ``put_back``                              -> test_a_wrong_argument_name_never_runs_on_the_default_target
* put back a tool whose pack left                -> test_put_back_leaves_out_a_tool_of_a_pack_that_left

Run: ``uv run pytest tests/unit/test_unknown_name_first_call.py -q``.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterable
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import tool_packs as tp
from acb_skills import unknown_tool as ut
from acb_skills.tool_guard import tool_name
from agent_framework import (
    Agent,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    Message,
)

from tests.unit.test_unknown_tool_answer import (
    OFFERED,
    ORG,
    RUN_KEY,
    _builder,
    _flag,
    _held_write,
    _in_run,
    _own,
    _pack_tool,
    _record,
    _Scripted,
    _tool_texts,
    _Withhold,
)


@pytest.fixture(autouse=True)
def seamless(monkeypatch):
    """Seamless tools on for the org of the run, and ``CHAT_TOOL_AUTOLOAD`` off."""
    settings = get_settings()
    monkeypatch.setattr(settings, "held_card_writes_orgs", "", raising=False)
    monkeypatch.setattr(settings, "seamless_tools_orgs", ORG, raising=False)
    _flag(monkeypatch, False)
    return settings


class _Batch(_Scripted):
    """A scripted model whose step is a list of calls ``(name, args)``, or a text."""

    def _inner_get_response(self, *, messages, stream, options, **kwargs):  # type: ignore[override]
        self.wire.append(self._out._prepare_messages_for_openai(list(messages)))
        self.tools.append([tool_name(t) for t in (options or {}).get("tools") or []])
        step = self.script.pop(0)
        n = len(self.wire)
        contents = [Content.from_text(step)] if isinstance(step, str) else [
            Content.from_function_call(f"c{n}-{i}", name, arguments=json.dumps(args))
            for i, (name, args) in enumerate(step)]
        if stream:
            async def _gen() -> AsyncIterable[ChatResponseUpdate]:
                yield ChatResponseUpdate(
                    contents=contents, role="assistant", response_id=f"r{n}", message_id=f"m{n}")
            return self._build_response_stream(_gen())

        async def _one() -> ChatResponse:
            return ChatResponse(messages=[Message("assistant", contents)], response_id=f"r{n}")
        return _one()


def _loader(offered: tuple[str, ...] = OFFERED, held: tuple[str, ...] = (),
            made: dict[str, list[Any]] | None = None) -> tp.LoadSkillTools:
    """The loader as ``_offer_pack_loader`` makes it with seamless tools on."""
    return tp.LoadSkillTools(offered=offered, run_key=RUN_KEY, record=_record(held),
                             build=_builder(made or {}), multi=True)


def _marked(slug: str, name: str, ran: list[str]) -> Any:
    """A tool of the pack *slug*, marked as the builder marks it."""
    made = _pack_tool(name, ran)
    setattr(made.func, tp.PACK_SLUG_ATTR, slug)
    return made


async def _drive(script: list[Any], loader: Any, *, stream: bool = True, live: tuple = (),
                 providers: tuple = ()) -> tuple[_Batch, list[tuple[str, bool]]]:
    """Run *script* on the production view. Gives the client, and each tool
    result as the member's step reads it: ``(text, success)``."""
    from orchestrator import executor
    from orchestrator._native_run_context import agent_with_providers
    from orchestrator.event_translator import tool_result_fields

    client = _Batch(script)
    agent = Agent(client=client, name="orchestrator", tools=[_own, _held_write, *live])
    view = agent_with_providers(agent, [tp.LoadSkillToolsProvider(loader), *providers])
    view = executor._unknown_tool_view([view], step=False)[0]
    assert not getattr(agent, "middleware", None), "the shared agent did not change"
    steps: list[tuple[str, bool]] = []

    def _read(contents: Any) -> None:
        steps.extend(tool_result_fields(c) for c in contents or []
                     if getattr(c, "type", "") == "function_result")

    with _in_run(loader):
        if stream:
            async for update in view.run([Message("user", ["go"])], stream=True):
                _read(update.contents)
        else:
            result = await view.run([Message("user", ["go"])])
            for message in result.messages:
                _read(message.contents)
    return client, steps


@pytest.mark.parametrize("stream", [False, True], ids=["batch", "stream"])
async def test_the_first_call_runs(stream: bool) -> None:
    """The model calls create_task ONCE, with Projects offered and not loaded."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    client, steps = await _drive([[("create_task", {"title": "t"})], "done"], loader, stream=stream)
    assert "create_task" not in client.tools[0], "non-vacuity: the request lacked the tool"
    assert ran == ["create_task:t"], "the first call ran, one time"
    assert steps == [("made", True)], "no failed step reached the member"
    assert loader.record.holds() == ("projects",)
    assert "create_task" in client.tools[1]


async def test_the_first_call_runs_in_a_held_chat() -> None:
    """A held chat sends each request a copy of the tool list. The load goes into
    the run's own list, so the call runs and the tool stays."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    client, steps = await _drive([[("create_task", {"title": "t"})], "done"], loader,
                                 providers=(_Withhold(),))
    assert "_held_write" not in client.tools[0], "non-vacuity: the model got a copy"
    assert (ran, steps) == (["create_task:t"], [("made", True)])
    assert "create_task" in client.tools[1]


async def test_a_call_beside_the_load_of_its_pack_runs() -> None:
    """The model loads the pack and calls its tool in ONE answer."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    _client, steps = await _drive(
        [[("load_skill_tools", {"pack": "projects"}), ("create_task", {"title": "t"})], "done"],
        loader)
    assert ran == ["create_task:t"]
    assert all(ok for _text, ok in steps) and len(steps) == 2, steps


async def test_two_calls_of_one_missing_pack_load_it_once() -> None:
    ran: list[str] = []
    loader = _loader(made={"projects": [
        _pack_tool("create_task", ran), _pack_tool("find_tasks", ran)]})
    _client, steps = await _drive(
        [[("create_task", {"title": "a"}), ("find_tasks", {"title": "b"}),
          ("create_task", {"title": "c"})], "done"], loader)
    assert sorted(ran) == ["create_task:a", "create_task:c", "find_tasks:b"]
    assert steps == [("made", True)] * 3
    assert loader.record.loads == {"projects": 1}


async def test_a_pack_that_left_mid_run_runs_on_the_first_call() -> None:
    """The run held Projects at its start, so the loader does not offer it. It
    left to make room, and the model calls its tool."""
    ran: list[str] = []
    loader = _loader(offered=("projects-bulk",), held=("projects",),
                     made={"projects": [_marked("projects", "create_task", ran)]})
    loader.record.leaves("projects")
    assert loader.record.holds() == ()
    _client, steps = await _drive([[("create_task", {"title": "t"})], "done"], loader)
    assert (ran, steps) == (["create_task:t"], [("made", True)])
    assert loader.record.holds() == ("projects",)


async def test_a_pack_that_loaded_and_left_again_runs_on_the_next_call() -> None:
    """The report of 2026-12-28: a loaded pack leaves for another one, and the
    model calls its tool again in the same turn."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_marked("projects", "create_task", ran)]})

    async def leave() -> str:
        """Another load moves Projects out."""
        live = view_tools[0]
        live[:] = [t for t in live if tool_name(t) != "create_task"]
        loader.record.leaves("projects")
        return "left"

    view_tools: list[list[Any]] = []
    real = ut.UnknownToolAnswer.load_for_calls

    async def spy(self: Any, live: list[Any], sent: Any, response: Any) -> None:
        view_tools[:] = [live]
        await real(self, live, sent, response)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ut.UnknownToolAnswer, "load_for_calls", spy)
        client, steps = await _drive(
            [[("create_task", {"title": "a"})], [("leave", {})],
             [("create_task", {"title": "b"})], "done"], loader, live=(leave,))
    assert "create_task" not in client.tools[2], "non-vacuity: the pack had left"
    assert ran == ["create_task:a", "create_task:b"]
    assert steps == [("made", True), ("left", True), ("made", True)]


async def test_a_load_never_moves_out_a_pack_of_the_same_answer(monkeypatch) -> None:
    """One answer calls a tool of a held pack and a tool of a missing one, and
    there is room for one pack only. The held pack stays for its call. The other
    call gets room at the next step. Without ``expects``, the load moves the held
    pack out and its call fails."""
    monkeypatch.setattr(tp, "tool_cap", lambda _on: 4)
    monkeypatch.setattr(tp, "SEAMLESS_REQUEST_TOOLS", 4)
    ran: list[str] = []
    held = _marked("projects", "create_task", ran)
    loader = _loader(offered=("projects-bulk",), held=("projects",),
                     made={"projects-bulk": [_marked("projects-bulk", "move_project", ran)]})
    _client, steps = await _drive(
        [[("move_project", {"title": "p"}), ("create_task", {"title": "t"})],
         [("move_project", {"title": "p"})], "done"], loader, live=(held,))
    assert "create_task:t" in ran, "the call of the held pack ran"
    assert ran[-1] == "move_project:p", "the other call ran at the next step"
    assert steps[-1] == ("made", True)
    assert not any(loader.record.flight.values()), "no mark stays"


async def test_the_second_missing_pack_of_one_answer_runs_later(monkeypatch) -> None:
    """One answer calls tools of TWO missing packs, and there is room for one. The
    second call is refused in that step. A later call of it loads its pack, because
    the first pack may leave then."""
    monkeypatch.setattr(tp, "tool_cap", lambda _on: 4)
    monkeypatch.setattr(tp, "SEAMLESS_REQUEST_TOOLS", 4)
    ran: list[str] = []
    loader = _loader(offered=("projects-bulk", "projects-plan"), made={
        "projects-bulk": [_marked("projects-bulk", "move_project", ran)],
        "projects-plan": [_marked("projects-plan", "set_recurrence", ran)]})
    client, steps = await _drive(
        [[("move_project", {"title": "a"}), ("set_recurrence", {"title": "b"})],
         [("set_recurrence", {"title": "b"})], "done"], loader)
    assert "set_recurrence" not in client.tools[1], "non-vacuity: there was room for one"
    assert ran == ["move_project:a", "set_recurrence:b"]
    assert [ok for _text, ok in steps] == [True, False, True]


async def test_a_pack_that_loads_without_the_tool_says_so() -> None:
    """The build left the called tool out, as it does for a held write. The call does
    not run, and no text says that the pack was loaded for it."""
    ran: list[str] = []
    loader = _loader(offered=("projects",), made={"projects": [_pack_tool("find_tasks", ran)]})
    client, steps = await _drive([[("create_task", {})], "done"], loader)
    text = _tool_texts(client.wire[1])[0]
    assert ran == [] and steps == [(ut.MEMBER_LINE, False)]
    assert text.startswith("Not run") and "PROJECTS TOOLS." in text
    assert ut.LOADED_WITHOUT.format(slug="projects", name="create_task") in text
    assert "was loaded for this call" not in text


def test_expects_leaves_no_mark() -> None:
    record = _loader(held=("projects",)).record
    with pytest.raises(ValueError), record.expects(["projects", ""]):
        assert record.flight == {"projects": 1} and "projects" in record.ran
        raise ValueError
    assert record.flight == {"projects": 0} and record.ran == set()


async def test_a_close_name_never_runs() -> None:
    """A wrong name must not run a tool that the model did not name."""
    ran: list[str] = []
    loader = _loader(offered=("projects",),
                     made={"projects": [_pack_tool("create_task", ran)]})
    client, steps = await _drive([[("create_taks", {"title": "t"})], "done"], loader)
    assert ran == [] and steps == [(ut.MEMBER_LINE, False)]
    assert "The closest tool is create_task" in _tool_texts(client.wire[1])[0]


async def test_with_both_flags_off_nothing_loads(seamless, monkeypatch) -> None:
    monkeypatch.setattr(seamless, "seamless_tools_orgs", "", raising=False)
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    client, _steps = await _drive([[("create_task", {})], "done"], loader)
    assert ran == [] and loader.record.holds() == ()
    assert _tool_texts(client.wire[1]) == [
        ut.SUGGEST_LOAD.format(name="create_task", slug="projects")]


async def test_a_pack_that_is_not_offered_never_loads(monkeypatch) -> None:
    """The loader refuses such a pack too, so the test also proves that nothing asks it."""
    asked: list[str] = []
    real = ut.UnknownToolAnswer._autoload

    async def autoload(self, name, offered, live_list, seen):
        if name in ut._owners(offered):
            asked.append(name)
        return await real(self, name, offered, live_list, seen)

    monkeypatch.setattr(ut.UnknownToolAnswer, "_autoload", autoload)
    ran: list[str] = []
    loader = _loader(offered=(), made={"projects": [_pack_tool("create_task", ran)]})
    await _drive([[("create_task", {})], "done"], loader)
    assert ran == [] and asked == [] and loader.record.holds() == ()


async def test_a_withheld_loader_loads_nothing() -> None:
    """A run that keeps ``load_skill_tools`` from the model lets no call load."""
    from acb_skills.tool_guard import WithholdTools
    from agent_framework import ContextProvider

    class _NoLoader(ContextProvider):
        def __init__(self) -> None:
            super().__init__("test_no_loader")

        async def before_run(self, *, agent, session, context, state) -> None:
            context.extend_middleware("test_no_loader", [
                WithholdTools(lambda t: tool_name(t) == tp.LOAD_TOOL)])

    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    await _drive([[("create_task", {})], "done"], loader, providers=(_NoLoader(),))
    assert ran == [] and loader.record.holds() == ()


async def test_the_model_reads_the_rules_and_the_member_does_not() -> None:
    """The rules of the pack follow the result, one time, and stay in each later
    request. The member's step holds the result only, also in a batch run."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("create_task", ran)]})
    client, steps = await _drive(
        [[("create_task", {"title": "t"})], [("_own", {})], "done"], loader, stream=False)
    first = _tool_texts(client.wire[1])[0]
    assert "made" in first and "PROJECTS TOOLS." in first
    assert ut.LOADED_FOR_CALL.format(slug="projects") in first
    assert "Call them from your next step" not in first
    assert first.count("PROJECTS TOOLS.") == 1
    assert _tool_texts(client.wire[2])[0] == first, "the request prefix stays the same"
    assert steps == [("made", True), ("own", True)]


async def test_a_refused_load_asks_the_loader_once() -> None:
    builds: list[str] = []

    async def build(slug, ctx, holds):
        builds.append(slug)

    # The loader of production, as `_loader` makes it, with a build that gives nothing.

    loader = tp.LoadSkillTools(offered=("projects",), run_key=RUN_KEY, record=_record(),
                               build=build, multi=True)
    client, steps = await _drive([[("create_task", {})], [("create_task", {})], "done"], loader)
    assert builds == ["projects"]
    assert steps == [(ut.MEMBER_LINE, False)] * 2
    assert _tool_texts(client.wire[1])[0].startswith(
        ut.LOAD_FAILED.format(name="create_task", slug="projects"))


def _edit_chat(ran: list[str]) -> Any:
    """A write with a DEFAULT target, as ``edit_chat``: an empty id is this chat."""
    from agent_framework import tool

    async def edit_chat(action: str, chat_id: str = "") -> str:
        ran.append(f"{action}:{chat_id or 'THIS CHAT'}")
        return "done"

    return tool(edit_chat, name="create_task", approval_mode="never_require")


@pytest.mark.parametrize("stream", [False, True], ids=["batch", "stream"])
async def test_a_wrong_argument_name_never_runs_on_the_default_target(stream: bool) -> None:
    """MAF drops an argument that the tool does not declare. A first call has no
    schema, so a guessed name for the target would act on the default target."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_edit_chat(ran)]})
    client, steps = await _drive(
        [[("create_task", {"action": "archive", "thread_id": "other"})],
         [("create_task", {"action": "archive", "chat_id": "other"})], "done"],
        loader, stream=stream)
    assert ran == ["archive:other"], "only the call with the real argument ran"
    assert [ok for _text, ok in steps] == [False, True]
    assert steps[0][0] == ut.MEMBER_LINE, "the member reads no argument name"
    assert "create_task" in client.tools[1], "the next request holds the tool"
    text = _tool_texts(client.wire[1])[0]
    assert "has no argument thread_id. Its arguments are: action, chat_id." in text
    assert "Not run" in text


async def test_a_wrong_name_holds_each_call_of_that_tool_and_no_other_tool() -> None:
    ran: list[str] = []
    loader = _loader(made={"projects": [_edit_chat(ran), _pack_tool("list_tasks", ran)]})
    _client, steps = await _drive(
        [[("create_task", {"action": "rename", "chat_id": "a"}),
          ("create_task", {"action": "rename", "id": "b"}),
          ("list_tasks", {"title": "x"})], "done"], loader)
    assert ran == ["list_tasks:x"]
    assert sorted(ok for _text, ok in steps) == [False, False, True]


async def test_a_held_call_loads_no_pack_with_a_close_name() -> None:
    """The held tool comes SECOND, so its name was never tried. ``create_tasks`` of
    ``projects-bulk`` is close. Mutation: let ``_rewrite`` load for a name that is
    in the live tools."""
    ran: list[str] = []
    loader = _loader(made={"projects": [_pack_tool("list_tasks", ran), _edit_chat(ran)],
                           "projects-bulk": [_pack_tool("create_tasks", ran)]})
    client, _steps = await _drive(
        [[("list_tasks", {}), ("create_task", {"action": "archive", "id": "x"})], "done"], loader)
    assert ran == ["list_tasks:"]
    assert loader.record.holds() == ("projects",), "no second pack came in"
    text = _tool_texts(client.wire[1])[1]
    assert text.startswith("Not run on this call. create_task is in your tools now."), text
    assert "has no argument id." in text


async def test_a_later_load_that_fails_leaves_no_unchecked_call(monkeypatch) -> None:
    """Mutation: call ``_hold_back`` after the loop and not in ``finally``."""
    ran: list[str] = []
    loader = _loader(offered=(*OFFERED, "email"), made={"projects": [_edit_chat(ran)]})
    asked: list[str] = []
    real = ut.UnknownToolAnswer._autoload

    async def _fails(self: Any, name: str, *args: Any) -> Any:
        asked.append(name)
        if name == "send_email":
            raise RuntimeError("the load failed")
        return await real(self, name, *args)

    monkeypatch.setattr(ut.UnknownToolAnswer, "_autoload", _fails)
    await _drive([[("create_task", {"action": "archive", "thread_id": "other"}),
                   ("send_email", {})], "done"], loader)
    assert asked[:2] == ["create_task", "send_email"], "non-vacuity: the later load raised"
    assert ran == []


async def test_broken_json_arguments_never_run() -> None:
    ran: list[str] = []
    call = Content.from_function_call("c1", "create_task", arguments='{"action": "arch')
    assert ut._undeclared(_edit_chat(ran), call) == ("raw",)
    assert ut._undeclared(object(), call) is None, "no schema to read: the call is held"


def test_put_back_leaves_out_a_tool_of_a_pack_that_left() -> None:
    loader = _loader(held=("projects",))
    answer = ut.UnknownToolAnswer(loader)
    here, gone = _marked("projects", "create_task", []), _marked("email", "send_email", [])
    answer._kept_out = [here, gone]
    live: list[Any] = []
    with _in_run(loader):
        answer.put_back(live)
        answer.put_back(live)
    assert live == [here]
