"""HRD-3 (task 2982): a pack tool reads an argument in the shape that its
schema declares (``chat_failure_modes.md`` §4.2 B3, §7 rule 2).

The guard is ``acb_skills.pack_tool_guard``. The hook is ``_pack_call`` in
``orchestrator._tool_injection``. The flag is ``TOOL_ARG_SHAPES`` (default off).

* Off: the tools, their schemas and their refusals are as before.
* On: for each object or list parameter of each pack tool, the JSON-string form
  passes the check of MAF, or gets a refusal that names the shape. It never
  gets "Invalid arguments". A native list for a ``str`` parameter that the
  tool parses (``STRING_PARAMS``) becomes that string. A real string never
  changes.

Each test names the mutation that turns it red. Run:
``uv run pytest tests/unit/test_tool_argument_shapes.py -q``.
"""
from __future__ import annotations

import inspect
import json
import types
import typing
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import get_settings
from acb_skills import pack_tool_guard as ptg
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp
from acb_skills.tool_guard import tool_name
from acb_skills.write_artifact import artifact_context
from agent_framework import FunctionTool
from agent_framework._tools import normalize_tools
from orchestrator import _tool_injection as ti

from tests.unit.test_pack_guards import _build, _run, _stub


@pytest.fixture(autouse=True)
def _agent_permission_off(monkeypatch) -> None:
    monkeypatch.setenv("AGENT_PERMISSION_MODE", "approve_all")


def _flag(monkeypatch, on: bool) -> None:
    monkeypatch.setattr(get_settings(), "tool_arg_shapes", on, raising=False)


def _owner_tools() -> list[tuple[str, str, Any]]:
    """Every real pack tool: ``(slug, owner, tool)``."""
    out = []
    for slug in sf.pack_slugs():
        owner = tp.pack(slug).owner
        module = ti._pack_owner_module(owner)
        assert module is not None, f"the owner {owner} of {slug} did not load"
        out += [(slug, owner, fn) for fn in ti._owner_pack_tools(slug, owner, module)
                if inspect.iscoroutinefunction(ti._pack_func(fn))]
    return out


def _sample(annotation: Any) -> Any:
    """A value that passes the check for *annotation* (required parameters)."""
    base = ptg._strip(annotation)
    origin = typing.get_origin(base)
    if origin is typing.Literal:
        return typing.get_args(base)[0]
    if origin in (typing.Union, types.UnionType):
        kept = [a for a in typing.get_args(base) if a is not type(None)]
        return _sample(kept[0]) if kept else None
    shape = ptg.shape_of(base)
    if shape == "object":
        return {}
    if shape == "array":
        return []
    if base is bool:
        return True
    if base is int:
        return 1
    if base is float:
        return 1.0
    return "x"


def _args_for(tool: FunctionTool, **given: Any) -> dict[str, Any]:
    args = {n: _sample(f.annotation) for n, f in tool.input_model.model_fields.items()
            if f.is_required()}
    args.update(given)
    return args


def _shaped(tool: FunctionTool) -> dict[str, str]:
    return {n: s for n, f in tool.input_model.model_fields.items()
            if (s := ptg.shape_of(f.annotation))}


def _wrap_all(monkeypatch, on: bool) -> list[tuple[str, FunctionTool]]:
    _flag(monkeypatch, on)
    made = []
    for slug, owner, fn in _owner_tools():
        wrapped = ti._pack_call(fn, owner, False, "key", slug)
        made.append((tool_name(fn), normalize_tools([wrapped])[0]))
    return made


def test_the_flag_is_off_by_default() -> None:
    """Mutation: default the setting to True → red."""
    from acb_common.settings import Settings

    assert Settings.model_fields["tool_arg_shapes"].default is False


def test_the_schema_of_every_pack_tool_is_the_same_on_and_off(monkeypatch) -> None:
    """The validator lives in the check, not in the schema. The model reads the
    same tool. Mutation: swap ``object`` for ``Any`` in an annotation, or add
    the validator as a ``Field`` → red."""
    off = {n: t.parameters() for n, t in _wrap_all(monkeypatch, False)}
    on = {n: t.parameters() for n, t in _wrap_all(monkeypatch, True)}
    assert off.keys() == on.keys() and len(on) > 200
    assert [n for n in on if on[n] != off[n]] == []


def test_a_json_string_passes_for_each_object_or_list_parameter(monkeypatch) -> None:
    """Mutation: skip ``install_annotations`` or ``install_tool_shapes`` → the
    JSON-string form is refused with "Invalid arguments" → red."""
    seen = 0
    for name, tool in _wrap_all(monkeypatch, True):
        for param, shape in _shaped(tool).items():
            text = "{}" if shape == "object" else "[]"
            try:
                got = tool._prepare_arguments(_args_for(tool, **{param: text}))
            except Exception as exc:
                pytest.fail(f"{name}.{param}: {exc}")
            assert got[param] == ({} if shape == "object" else []), f"{name}.{param}"
            seen += 1
    assert seen >= 40, "the sweep found too few object and list parameters"


def test_a_json_string_that_does_not_read_is_noted_for_a_refusal(monkeypatch) -> None:
    """The check passes with an empty value, and the guard refuses the call
    with text that names the shape. Never "Invalid arguments". Mutation: let a
    bad string through to the check of pydantic → "Invalid arguments" → red."""
    for name, tool in _wrap_all(monkeypatch, True):
        for param, shape in _shaped(tool).items():
            for bad in ('{"a": ', "[1, 2", "[]" if shape == "object" else "{}"):
                ptg.take_bad(name)
                try:
                    tool._prepare_arguments(_args_for(tool, **{param: bad}))
                except Exception as exc:
                    pytest.fail(f"{name}.{param} {bad}: {exc}")
                assert ptg.take_bad(name) == ((param, shape),), f"{name}.{param} {bad}"
                text = ptg.bad_shape_text(param, shape)
                assert text.startswith("Refused:") and param in text
                assert "Invalid arguments" not in text


def test_a_shape_param_is_an_object_or_array_in_the_schema(monkeypatch) -> None:
    """A field whose JSON schema says ``string`` must not count as a list.
    Mutation: count ``str`` as an array in ``shape_of`` → red."""
    for name, tool in _wrap_all(monkeypatch, False):
        props = tool.parameters().get("properties", {})
        for param, shape in _shaped(tool).items():
            kinds = {props[param].get("type")} | {
                a.get("type") for a in props[param].get("anyOf", [])}
            assert shape in kinds, f"{name}.{param}: {props[param]}"


async def _call(tool: FunctionTool, **args: Any) -> str:
    out = await tool.invoke(arguments=args)
    return "".join(getattr(c, "text", str(c)) for c in out)


def _stub_pack_tool() -> tuple[list[dict[str, Any]], Any]:
    seen: list[dict[str, Any]] = []

    async def tool(to: list[str] | None = None, subject: str = "",
                   manifest: dict[str, Any] | None = None) -> str:
        seen.append({"to": to, "subject": subject, "manifest": manifest})
        return "ok"

    tool.__name__ = "read_email"
    tool.__tool_risk__ = {"read_only": True, "destructive": False,  # type: ignore[attr-defined]
                          "idempotent": True, "open_world": False}
    return seen, tool


async def test_a_plain_function_reads_json_strings_and_keeps_real_strings(
    monkeypatch,
) -> None:
    """Through the whole pack seam: ``_pack_tools``, the input model of MAF,
    the call. A real string (``subject``) never changes, also when it starts
    with ``[``. Mutation: parse every string, not only a list or object
    parameter → ``subject`` becomes a list → red."""
    _flag(monkeypatch, True)
    seen, tool = _stub_pack_tool()
    with _run():
        build = await _build("email", _stub(tool))
        made = normalize_tools(list(build.tools))[0]
        assert await _call(made, to='["a@x.test", "b@x.test"]', subject="[urgent] hi",
                           manifest='{"k": 1}') == "ok"
        assert seen[-1] == {"to": ["a@x.test", "b@x.test"], "subject": "[urgent] hi",
                            "manifest": {"k": 1}}
        assert await _call(made, to=["c@x.test"]) == "ok"  # a native list still works
        assert seen[-1]["to"] == ["c@x.test"]
        before = len(seen)
        text = await _call(made, manifest='{"k": ')
        assert text.startswith("Refused:") and "manifest" in text and "JSON object" in text
        assert "Invalid arguments" not in text and len(seen) == before
        assert (await _call(made, to='{"a": 1}')).startswith("Refused:")  # the other container
        assert len(seen) == before, "the body must not run with an empty value"


async def test_with_the_flag_off_a_json_string_is_refused_as_before(monkeypatch) -> None:
    """Ship dark. Mutation: read the flag the wrong way round → red."""
    _flag(monkeypatch, False)
    seen, tool = _stub_pack_tool()
    with _run():
        build = await _build("email", _stub(tool))
        made = normalize_tools(list(build.tools))[0]
        with pytest.raises(Exception, match="Invalid arguments"):
            await made.invoke(arguments={"to": '["a@x.test"]'})
        assert seen == []


def _projects_tool(name: str, param: str, seen: list[Any]) -> FunctionTool:
    scope: dict[str, Any] = {}
    exec(f"async def {name}({param}: str) -> str:\n    seen.append({param})\n    return 'ok'",
         {"seen": seen}, scope)
    fn = scope[name]
    fn.__tool_risk__ = {"read_only": False, "destructive": False, "idempotent": False}
    return FunctionTool(name=name, description="d", func=fn)


@pytest.mark.parametrize(("name", "slug", "param", "value", "expect"), [
    ("create_tasks", "projects-bulk", "tasks", [{"title": "a"}], '[{"title": "a"}]'),
    ("update_tasks", "projects-bulk", "changes", [{"task_id": "t"}], '[{"task_id": "t"}]'),
    ("link_tasks_batch", "projects-plan", "links", [{"from_task_id": "a"}],
     '[{"from_task_id": "a"}]'),
    ("create_tags", "projects-structure", "tags", ["x", {"name": "y"}], '["x", {"name": "y"}]'),
    ("create_types", "projects-structure", "types", [{"name": "y"}], '[{"name": "y"}]'),
    ("file_tasks", "projects-bulk", "moves", [{"task_id": "a"}], '[{"task_id": "a"}]'),
    ("add_subtasks", "projects", "titles", ["one", "two"], "one\ntwo"),
])
async def test_a_native_list_becomes_the_string_of_a_str_batch_parameter(
    monkeypatch, name, slug, param, value, expect,
) -> None:
    """The Projects tools are ``FunctionTool`` objects with their own input
    model. Mutation: drop the tool from ``STRING_PARAMS``, or skip
    ``install_tool_shapes`` → "Invalid arguments" → red."""
    _flag(monkeypatch, True)
    seen: list[Any] = []
    tool = _projects_tool(name, param, seen)
    with _run():
        build = await ti._pack_tools(slug, artifact_context(), module=_stub(tool))
        made = build.tools[0]
        assert await _call(made, **{param: value}) == "ok"
        assert seen[-1] == expect
        assert await _call(made, **{param: "keep me"}) == "ok"  # a real string stays
        assert seen[-1] == "keep me"


def test_the_table_of_str_batch_params_tells_the_truth() -> None:
    """Each entry is a ``str`` parameter of a real Projects tool, or of the
    floor tool ``ask_questions`` (task 6156), and the tool reads JSON.
    Mutation: add an entry for a parameter that is no ``str`` or that no tool
    parses (a typo in a name) → red."""
    import skill_projects as sp
    from acb_skills import ask_tools

    for name, params in ptg.STRING_PARAMS.items():
        owner = ask_tools if name == "ask_questions" else sp
        fn = inspect.unwrap(getattr(owner, name))
        hints = typing.get_type_hints(fn)
        for param, mode in params.items():
            assert hints[param] is str, f"{name}.{param}"
            assert mode in ("json", "lines"), f"{name}.{param}"
            if mode == "json":
                assert "JSON" in (fn.__doc__ or ""), f"{name}.{param} documents no JSON"


def test_coerce_never_changes_a_real_string_or_a_scalar() -> None:
    """Mutation: parse a string that starts with a letter → red."""
    shapes = {"items": "array", "obj": "object"}
    assert ptg.coerce_arguments({"items": "hello", "n": 1}, shapes) == {"items": "hello", "n": 1}
    assert ptg.coerce_arguments({"items": " [1] "}, shapes) == {"items": [1]}
    assert ptg.coerce_arguments({"obj": '{"a": 1}'}, shapes) == {"obj": {"a": 1}}
    assert json.loads(ptg.coerce_arguments({"t": [1]}, {}, {"t": "json"})["t"]) == [1]
    assert ptg.coerce_arguments({"t": 5}, {}, {"t": "json"}) == {"t": 5}
    assert ptg.coerce_arguments({"t": ["a", 1]}, {}, {"t": "lines"}) == {"t": ["a", 1]}


def test_shape_of_reads_only_a_declared_object_or_list() -> None:
    """A ``str``, a scalar and ``Any`` are never touched. Mutation: drop the
    ``str`` exclusion in ``shape_of`` (``str`` is a ``Sequence``) → red."""
    from collections.abc import Mapping, Sequence

    assert ptg.shape_of(list[str]) == "array"
    assert ptg.shape_of(list[str] | None) == "array"
    assert ptg.shape_of(Sequence[str]) == "array"
    assert ptg.shape_of(dict[str, Any]) == "object"
    assert ptg.shape_of(Mapping[str, Any] | None) == "object"
    assert ptg.shape_of(typing.Annotated[list[int], "a list"]) == "array"
    for plain in (str, str | None, bytes, int, bool, float, Any, list[str] | dict[str, Any]):
        assert ptg.shape_of(plain) is None, plain


@pytest.mark.parametrize(("tool_name_", "param", "shape", "string"), [
    # Production 2026-11-13 and 11-14: MAF said "Input should be a valid dictionary / list".
    ("studio_save", "manifest", "object", '{"name": "App", "objects": []}'),
    ("studio_patch", "ops", "array", '[{"op": "add", "path": "/x", "value": 1}]'),
    # STU-AF10b-3: the spec of a saved view. A model sends the object as a JSON string.
    ("studio_view_manage", "spec", "object", '{"layout": "table", "columns": ["a"]}'),
])
def test_the_studio_calls_of_production_read_a_json_string(
    monkeypatch, tool_name_, param, shape, string,
) -> None:
    """``studio_save`` got ``manifest`` and ``studio_patch`` got ``ops`` as a
    JSON string. Mutation: drop the Studio pack from the shape install → the
    check says "Input should be a valid ..." → red."""
    tools = dict(_wrap_all(monkeypatch, True))
    assert tool_name_ in tools, f"{tool_name_} is no pack tool"
    tool = tools[tool_name_]
    assert _shaped(tool)[param] == shape
    got = tool._prepare_arguments(_args_for(tool, **{param: string}))
    assert got[param] == json.loads(string)
    ptg.take_bad(tool_name_)
    tool._prepare_arguments(_args_for(tool, **{param: '{"a": '}))  # must not raise
    assert ptg.take_bad(tool_name_) == ((param, shape),)


# ── Task 6156: the floor tools and the MCP tools ────────────────────────────
#
# Production, 2026-12-03 to 12-10, 15 failed calls. An MCP tool got its object
# parameters as JSON strings, and each string read as an object (8 calls).
# ``make_document`` (3) and ``ask_questions`` (4) got a JSON string that does
# not parse: one closing bracket short. The first kind now runs. The second
# kind gets a refusal that names the shape and the next step, and no body and
# no server gets the call. The fixtures below are synthetic.
#
# MAF shows the model "Error: Argument parsing failed." and no detail, because
# ``include_detailed_errors`` is off in production. So each call below runs
# with MAF's default configuration, and each test reads what the model reads.

#: The schema of an MCP tool, as a server lists it.
_MCP_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tool_name": {"type": "string"},
        "body": {"type": "object"},
        "query_params": {"type": "object"},
        "path_params": {"type": ["object", "null"]},
        "ids": {"type": "array"},
        "note": {"type": "string"},
        "either": {"anyOf": [{"type": "object"}, {"type": "string"}]},
    },
    "required": ["tool_name"],
}
_BODY = '{"customer_id": "c-1", "lines": [{"qty": 2}]}'
#: The production shape: the same object, one closing brace short.
_SHORT = _BODY[:-1]
#: What MAF alone shows the model for a bad argument.
_MAF_ONLY = "Error: Argument parsing failed."


@pytest.fixture(autouse=True)
def _no_notes_between_tests():
    """A note of one test never reaches the next one."""
    ptg._BAD.set(())
    yield
    ptg._BAD.set(())


def _mcp_function(seen: list[dict[str, Any]], name: str = "books-mcp_executeTool",
                  remote: str = "executeTool") -> FunctionTool:
    """An MCP function as ``MCPStreamableHTTPTool`` builds it: the server's
    JSON schema is the input model. The call records what reaches the server."""
    from orchestrator import _maf_mcp

    async def call_server(**kwargs: Any) -> str:
        _maf_mcp._note_server_answer()
        seen.append(kwargs)
        return "ok"

    return FunctionTool(name=name, func=call_server, description="d", input_model=_MCP_SCHEMA,
                        additional_properties={"_mcp_is_tool": True,
                                               "_mcp_remote_name": remote})


def _mcp_server(fn: FunctionTool, *, always_confirm: bool = False,
                hints: dict[str, bool] | None = None) -> Any:
    """One attached server of *fn*. By default its tool can change data."""
    from orchestrator import _maf_mcp

    remote = fn.additional_properties["_mcp_remote_name"]
    return types.SimpleNamespace(
        name="books", _functions=[fn], _ws8c_always_confirm=always_confirm,
        _ws8c_tool_meta={remote: _maf_mcp.ToolMeta(
            hints=hints or {"destructiveHint": True}, description="d")})


async def _through_maf(fn: FunctionTool, server: Any | None,
                       arguments: dict[str, Any]) -> str:
    """One model call of *fn* as MAF runs it in production:
    ``_auto_invoke_function`` with MAF's default configuration, and the real
    ``McpPermissionGate`` of a member's run as its middleware. With *server*
    None, the call runs with no middleware. Returns what the model reads."""
    from agent_framework import Content
    from agent_framework._middleware import FunctionMiddlewarePipeline
    from agent_framework._tools import (
        _auto_invoke_function,
        normalize_function_invocation_configuration,
    )
    from orchestrator import _maf_mcp

    config = normalize_function_invocation_configuration(None)
    assert config["include_detailed_errors"] is False, "not the production default"
    pipeline = None
    if server is not None:
        gate = _maf_mcp.McpPermissionGate(tools=[server], member_present=True)
        pipeline = FunctionMiddlewarePipeline(gate)
    call = Content.from_function_call(call_id="call-1", name=fn.name, arguments=arguments)
    out = await _auto_invoke_function(
        call, config=config, tool_map={fn.name: fn}, middleware_pipeline=pipeline)
    return str(out.result)


@pytest.fixture
def _card_queue():
    """Path A of ``request_confirmation``: the native run's event queue."""
    import asyncio

    from orchestrator import executor

    queue: asyncio.Queue[Any] = asyncio.Queue()
    token = executor._active_run_queue.set(queue)
    executor._pending_user_input.clear()
    try:
        yield queue
    finally:
        executor._active_run_queue.reset(token)
        executor._pending_user_input.clear()


def _assert_shape_answer(result: str, param: str, what: str = "a JSON object") -> None:
    """The model reads the shape and the next step, not MAF's bare line."""
    assert f"{param} must be {what}" in result, result
    assert f"Next: send {param} as {what} itself" in result, result
    assert _MAF_ONLY not in result, "the model read only MAF's line"


def test_schema_shapes_reads_only_a_top_level_object_or_list() -> None:
    """Mutation: count ``anyOf`` or a type list with ``string`` → ``either``
    shows up → red. Drop the ``null`` rule → ``path_params`` is missing → red."""
    assert ptg.schema_shapes(_MCP_SCHEMA) == {
        "body": "object", "query_params": "object", "path_params": "object", "ids": "array"}
    assert ptg.schema_shapes({"properties": {"x": {"type": ["object", "string"]}}}) == {}
    assert ptg.schema_shapes({"properties": {"x": {"$ref": "#/$defs/X"}}}) == {}
    assert ptg.schema_shapes({"type": "object"}) == {}
    assert ptg.schema_shapes(None) == {}


async def test_an_mcp_object_sent_as_a_json_string_runs_and_the_card_shows_the_object(
    monkeypatch, _card_queue,
) -> None:
    """The production case ``Invalid type for 'body'``, through MAF and the
    real gate of a server that always confirms. The card shows the parsed
    object, and the server gets the same object. Mutation: skip
    ``install_arg_shapes`` → MAF refuses → red. Read the string after the gate
    (in the call) → the card shows the quoted string → red."""
    import asyncio

    from orchestrator import _maf_mcp, executor

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn, always_confirm=True)
    assert _maf_mcp.install_arg_shapes(server) == 1
    task = asyncio.create_task(_through_maf(
        fn, server, {"tool_name": "create_invoice", "body": _BODY,
                     "query_params": '{"org": "o-1"}'}))
    while True:
        event = await asyncio.wait_for(_card_queue.get(), timeout=10)
        if event and event.get("name") == "confirmation_requested":
            card = event["value"]
            break
    executor._pending_user_input[card["request_id"]].set_result({"answer": "APPROVE"})
    result = await asyncio.wait_for(task, timeout=10)
    assert _MAF_ONLY not in result and "ok" in result
    assert seen == [{"tool_name": "create_invoice", "body": json.loads(_BODY),
                     "query_params": {"org": "o-1"}}]
    shown = card["context"]
    assert '"customer_id": "c-1"' in shown, "the card did not show the parsed object"
    assert '\\"customer_id\\"' not in shown, "the card showed the JSON string"


@pytest.mark.parametrize("param", ["query_params", "body"])
async def test_each_production_param_of_an_mcp_tool_reads_a_json_string(
    monkeypatch, param,
) -> None:
    """``query_params`` of ``getSchema`` and ``listTools``, and ``body`` of
    ``executeTool``, in a member's run with no card. Mutation: drop the
    schema branch of ``_tool_shapes`` → MAF refuses → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen, name="books-mcp_getSchema", remote="getSchema")
    server = _mcp_server(fn)
    _maf_mcp.install_arg_shapes(server)
    result = await _through_maf(fn, server, {"tool_name": "x", param: '{"a": 1}'})
    assert "ok" in result and seen == [{"tool_name": "x", param: {"a": 1}}]


@pytest.mark.parametrize("bad", [_SHORT, "customer c-1", "[1, 2]", '"text"'])
async def test_an_mcp_string_that_does_not_read_gets_the_shape_and_the_next_step(
    monkeypatch, bad,
) -> None:
    """With MAF's default configuration, the model reads the shape and the
    next step, from the gate. The server never gets the call. Mutation: drop
    the note check of ``McpPermissionGate`` → the model reads only "Argument
    parsing failed." → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn)
    _maf_mcp.install_arg_shapes(server)
    result = await _through_maf(fn, server, {"tool_name": "x", "body": bad})
    assert seen == [], "the server got a call that did not read"
    _assert_shape_answer(result, "body")


async def test_the_gate_refuses_a_bad_string_before_its_card(monkeypatch, _card_queue) -> None:
    """A server that always confirms shows no card for a call that cannot run.
    Mutation: move the note check after the card → a card shows → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn, always_confirm=True)
    _maf_mcp.install_arg_shapes(server)
    result = await _through_maf(fn, server, {"tool_name": "x", "body": _SHORT})
    assert _card_queue.empty(), "a card showed for a call that cannot run"
    assert seen == []
    _assert_shape_answer(result, "body")


async def test_with_no_gate_a_bad_string_is_still_refused(monkeypatch) -> None:
    """No empty value takes the place of the string, so a run with no gate
    gets MAF's own refusal, and the server never gets the call. Mutation:
    replace the string with ``{}`` as a pack tool does → the server gets
    ``body={}`` → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    _maf_mcp.install_arg_shapes(_mcp_server(fn))
    result = await _through_maf(fn, None, {"tool_name": "x", "body": _SHORT})
    assert seen == [] and _MAF_ONLY in result


async def test_a_bad_mcp_argument_writes_no_failure_row(monkeypatch) -> None:
    """A bad argument of the model is no fault of our code or of a server, so
    no capture site writes a row (``mcp_exception`` or any other). Mutation:
    raise a class of ours from the check → C5 writes ``mcp_exception`` → red."""
    from acb_common import failure_log
    from agent_framework._tools import _FunctionArgumentValidationError
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    rows: list[Any] = []
    monkeypatch.setattr(failure_log, "record_tool_failure", lambda *a, **k: rows.append(k))
    monkeypatch.setattr(_maf_mcp, "_record_mcp_failure", lambda exc, name: rows.append(exc))
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn)
    _maf_mcp.install_arg_shapes(server)
    await _through_maf(fn, server, {"tool_name": "x", "body": _SHORT})
    assert rows == []
    with pytest.raises(_FunctionArgumentValidationError) as caught:
        fn._prepare_arguments({"tool_name": "x", "body": _SHORT})
    assert type(caught.value) is _FunctionArgumentValidationError, "not MAF's own class"
    assert _maf_mcp._maf_signal(caught.value), "C5 would record it"


async def test_a_well_formed_mcp_call_is_unchanged_and_logs_nothing(monkeypatch) -> None:
    """A native object, a real string and an ``anyOf`` string stay as they
    are, and nothing logs ``tool_args.coerced``. A string inside the object
    stays a string. Mutation: parse every string → ``note`` or ``either``
    becomes an object → red."""
    import structlog
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn)
    _maf_mcp.install_arg_shapes(server)
    args = {"tool_name": "x", "body": {"inner": '{"a": 1}'}, "note": '{"keep": "me"}',
            "either": '{"b": 2}', "ids": [1, 2]}
    with structlog.testing.capture_logs() as logs:
        result = await _through_maf(fn, server, dict(args))
    assert "ok" in result and seen == [args]
    assert not [e for e in logs if e.get("event") == "tool_args.coerced"]


async def test_a_string_inside_a_parsed_object_stays_a_string(monkeypatch) -> None:
    """Only the top level is read. Mutation: parse the values of a parsed
    object too → ``inner`` becomes an object → red."""
    import structlog
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn)
    _maf_mcp.install_arg_shapes(server)
    with structlog.testing.capture_logs() as logs:
        await _through_maf(fn, server, {"tool_name": "x", "body": '{"inner": "{\\"a\\": 1}"}'})
    assert seen == [{"tool_name": "x", "body": {"inner": '{"a": 1}'}}]
    coerced = [e for e in logs if e.get("event") == "tool_args.coerced"]
    assert coerced == [{"event": "tool_args.coerced", "tool": "books-mcp_executeTool",
                        "param": "body", "log_level": "info"}], "the line must hold no value"


async def test_a_huge_string_is_never_parsed_for_an_mcp_tool(monkeypatch) -> None:
    """A string over ``MAX_JSON_CHARS`` is refused before ``json.loads`` sees
    it. Mutation: drop the length check → the spy sees the parse → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    parsed: list[int] = []

    def spy(text: str, *a: Any, **k: Any) -> Any:
        parsed.append(len(text))
        return json.loads(text, *a, **k)

    monkeypatch.setattr(ptg, "json", types.SimpleNamespace(loads=spy, dumps=json.dumps))
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn)
    _maf_mcp.install_arg_shapes(server)
    huge = '{"a": "' + "x" * ptg.MAX_JSON_CHARS + '"}'
    result = await _through_maf(fn, server, {"tool_name": "x", "body": huge})
    assert seen == [] and parsed == [], "a huge string reached json.loads"
    _assert_shape_answer(result, "body")


def test_a_long_json_string_still_parses_for_a_pack_tool(monkeypatch) -> None:
    """The size limit is of the new paths only. A pack tool, whose guard is on
    in production, reads a long JSON string as before (both of its paths).
    Mutation: bound the pack path too → the long manifest is noted bad → red."""
    tools = dict(_wrap_all(monkeypatch, True))
    tool = tools["studio_save"]
    long = json.dumps({"name": "App", "objects": [], "note": "x" * (ptg.MAX_JSON_CHARS + 10)})
    got = tool._prepare_arguments(_args_for(tool, manifest=long))
    assert got["manifest"] == json.loads(long)
    assert ptg.take_bad("studio_save") == ()
    from pydantic import create_model

    check = ptg._validator("t", "manifest", "object")
    model = create_model("M", manifest=(typing.Annotated[dict[str, Any], check], ...))
    assert model(manifest=long).manifest == json.loads(long)
    assert ptg.take_bad("t") == ()


async def test_with_the_flag_off_an_mcp_tool_refuses_as_before(monkeypatch) -> None:
    """Ship dark. Mutation: read the flag the wrong way round → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, False)
    seen: list[dict[str, Any]] = []
    fn = _mcp_function(seen)
    server = _mcp_server(fn, hints={"readOnlyHint": True})
    assert _maf_mcp.install_arg_shapes(server) == 0
    result = await _through_maf(fn, server, {"tool_name": "x", "body": _BODY})
    assert seen == [] and _MAF_ONLY in result


async def test_each_load_of_the_mcp_list_installs_the_shapes_once(monkeypatch) -> None:
    """``RunScopedMCPTool`` runs the install after each load of the list, and
    a function that it keeps is not changed twice. The holder says that its
    server lists no tools, so the load of MAF changes nothing, and the
    function stands for one that an earlier load made. Mutation: drop
    ``_shaping_args`` from the class → no mark → red."""
    from orchestrator import _maf_mcp

    _flag(monkeypatch, True)
    fn = _mcp_function([])
    scoped = _maf_mcp._run_scoped_tool_class()
    holder = types.SimpleNamespace(name="books", _functions=[fn], _supports_tools=False)
    await scoped._load_tools_locked(holder)
    assert fn.__dict__.get(ptg.SHAPES_ATTR) == id(fn)
    first = fn._prepare_arguments
    await scoped._load_tools_locked(holder)
    assert fn._prepare_arguments is first, "a reload wrapped the function twice"
    assert fn._prepare_arguments({"tool_name": "x", "body": _BODY})["body"] == json.loads(_BODY)


#: A Custom App granted to the agent, with one action of each JSON type.
_APP_MANIFEST: dict[str, Any] = {"actions": [{
    "name": "add_row", "kind": "storage.set", "description": "Add a row.",
    "params": {"row": {"type": "object"}, "tags": {"type": "array"},
               "title": {"type": "string"}, "count": {"type": "integer"}},
}]}


def _floor_tools(monkeypatch, on: bool = True) -> dict[str, FunctionTool]:
    """The platform tools that ``_inject_agent_tools`` gives a native MAF
    agent in the default permission mode, as MAF makes them, by name. They
    hold the floor, one granted app action and the workflow trio."""
    import orchestrator.app_tools as app_tools

    _flag(monkeypatch, on)
    monkeypatch.setenv("AGENT_PERMISSION_MODE", "enforce")
    monkeypatch.setattr(ti, "_build_registry_block", lambda: "Registered agents: (stub)")
    monkeypatch.setattr(ti, "_load_disabled_skill_families", lambda name: frozenset())
    monkeypatch.setattr(app_tools, "_granted_live_apps",
                        lambda name: [("demo-app", _APP_MANIFEST)])
    ti._build_injected_tools_addendum.cache_clear()
    agent = types.SimpleNamespace(name="fake-agent",
                                  default_options={"tools": [], "instructions": "Base."})
    try:
        ti._inject_agent_tools([agent], agent_name="fake-agent", agent_config={})
    finally:
        ti._build_injected_tools_addendum.cache_clear()
    pool = agent.default_options["tools"]
    return {t.name: t for t in normalize_tools(list(pool))}


async def _floor_call(tool: FunctionTool, arguments: dict[str, Any]) -> str:
    """One model call of a floor tool as MAF runs it, with MAF's default
    configuration and no middleware. Returns what the model reads."""
    from agent_framework import Content
    from agent_framework._tools import (
        _auto_invoke_function,
        normalize_function_invocation_configuration,
    )

    call = Content.from_function_call(call_id="call-1", name=tool.name, arguments=arguments)
    out = await _auto_invoke_function(
        call, config=normalize_function_invocation_configuration(None),
        tool_map={tool.name: tool})
    return str(out.result)


def test_make_document_reads_its_spec_as_a_json_string(monkeypatch) -> None:
    """The production case ``Input should be a valid dictionary`` for
    ``spec``, through the injection and the input model of MAF. Mutation:
    drop ``_install_floor_shapes`` → MAF refuses → red."""
    tool = _floor_tools(monkeypatch)["make_document"]
    spec = '{"format": "pdf", "title": "T", "slides": [{"type": "title"}]}'
    assert tool._prepare_arguments({"spec": spec}) == {"spec": json.loads(spec)}
    assert tool._prepare_arguments({"spec": {"format": "pdf"}}) == {"spec": {"format": "pdf"}}


@pytest.mark.parametrize("bad", [
    '{"format": "pdf", "slides": [{"type": "title"]}',  # production: a } left out inside
    "a pdf deck", "[1]"])
async def test_make_document_answers_a_spec_that_does_not_read(monkeypatch, bad) -> None:
    """The real ``make_document`` of the injection, with MAF's default
    configuration. The gate wrapper answers with the shape and the next step
    before any card or body. Mutation: drop ``shape_refusal`` from the gate
    wrapper → the body runs with ``spec={}`` → red. Leave the pydantic error
    of MAF → the model reads only "Argument parsing failed." → red."""
    tool = _floor_tools(monkeypatch)["make_document"]
    result = await _floor_call(tool, {"spec": bad})
    _assert_shape_answer(result, "spec")


async def test_a_floor_body_never_runs_on_a_string_that_does_not_read(monkeypatch) -> None:
    """Through ``tool.invoke`` of MAF and the gate wrapper. Mutation: drop
    ``shape_refusal`` from the gate wrapper → the body runs with ``{}`` →
    red."""
    ran: list[Any] = []

    async def make_document(spec: dict[str, Any]) -> str:
        ran.append(spec)
        return "ok"

    _flag(monkeypatch, True)
    gated = ti._gate_injected_tool(make_document)
    ti._install_floor_shapes([gated])
    tool = normalize_tools([gated])[0]
    text = await _call(tool, spec=_SHORT)
    _assert_shape_answer(text, "spec")
    assert ran == []


async def test_a_floor_body_gets_the_parsed_value(monkeypatch) -> None:
    """Through ``tool.invoke`` of MAF and the gate wrapper. Mutation: skip the
    floor install → MAF refuses → red."""
    ran: list[Any] = []

    async def make_document(spec: dict[str, Any]) -> str:
        ran.append(spec)
        return "ok"

    _flag(monkeypatch, True)
    gated = ti._gate_injected_tool(make_document)
    ti._install_floor_shapes([gated])
    tool = normalize_tools([gated])[0]
    assert await _call(tool, spec='{"format": "pdf"}') == "ok"
    assert ran == [{"format": "pdf"}]


def test_a_note_of_another_call_never_refuses_this_one() -> None:
    """The gate wrapper counts a note only when the call holds the empty value
    that took the place of the string. Mutation: drop the value check of
    ``shape_refusal`` → a good call is refused → red."""
    ptg._note_bad("make_document", "spec", "object")
    assert ptg.shape_refusal("make_document", {"spec": {"format": "pdf"}}) is None
    ptg._note_bad("make_document", "spec", "object")
    assert ptg.shape_refusal("make_document", {"spec": {}}) == ptg.bad_shape_text(
        "spec", "object")
    assert ptg.take_bad("make_document") == ()


def test_a_note_of_an_mcp_check_stays_for_its_gate() -> None:
    """The check of an MCP tool keeps the string, so its note does not match
    an empty value. A reader before the gate (the dry-run door) leaves it for
    ``McpPermissionGate``. Mutation: clear the notes with no match → the gate
    finds none → red."""
    ptg._note_bad("books-mcp_executeTool", "body", "object")
    assert ptg.shape_problem("books-mcp_executeTool", {"body": _SHORT}) is None
    assert ptg.take_bad("books-mcp_executeTool") == (("body", "object"),)


def test_unread_params_reads_a_check_and_leaves_the_call_alone() -> None:
    """Mutation: read the notes in the caller's context → the caller's note
    is lost, or the check's note leaks to the caller → red."""
    ptg._note_bad("caller", "x", "object")

    def check() -> str:
        ptg._note_bad("make_document", "spec", "object")
        return "done"

    assert ptg.unread_params(check) == ("done", ("spec",))
    assert ptg.take_bad("caller") == (("x", "object"),)
    assert ptg.take_bad("make_document") == ()


def test_only_a_wrapper_that_checks_gets_the_floor_shapes(monkeypatch) -> None:
    """An empty value never reaches a body that no gate wrapper guards.
    Mutation: drop the ``__checks_arg_shapes__`` test → the plain function
    gets the validator → red."""
    async def make_document(spec: dict[str, Any]) -> str:
        return "ok"

    _flag(monkeypatch, True)
    before = dict(make_document.__annotations__)
    ti._install_floor_shapes([make_document])
    assert make_document.__annotations__ == before


#: Values that a model sends, for any parameter.
_ANY_SAMPLES: list[Any] = [
    "x", "", "{}", "[]", '{"a": 1}', "[1]", '{"a": ', "null", 3, 1.5, True, None,
    {}, [], {"a": 1}, [1], ["x"]]


def test_no_floor_call_that_passes_today_changes(monkeypatch) -> None:
    """For each tool of the injection (the floor, an app action, the workflow
    trio) and each of its parameters: what the check of MAF takes with the flag
    off, it takes with the flag on, with the same result. Only a value that MAF
    refuses today may change. Mutation: refuse a string before the check of
    the tool (no ``handler`` first), or parse a ``str`` parameter → red."""
    import contextvars

    off = _floor_tools(monkeypatch, on=False)
    on = _floor_tools(monkeypatch, on=True)
    assert {"app_demo_app_add_row", "run_workflow", "list_workflows",
            "get_workflow_run", "make_document"} <= on.keys(), sorted(on)
    assert _shaped(on["app_demo_app_add_row"]) == {"row": "object", "tags": "array"}

    def sweep() -> tuple[int, set[str]]:
        seen, names = 0, set()
        for name, before in off.items():
            after = on[name]
            for param in before.input_model.model_fields:
                names.add(name)
                for value in _ANY_SAMPLES:
                    args = _args_for(before, **{param: value})
                    try:
                        want = before._prepare_arguments(dict(args))
                    except Exception:
                        continue  # refused today: the flag may make it pass
                    got = after._prepare_arguments(dict(args))
                    assert got == want, f"{name}.{param} {value!r}"
                    seen += 1
        return seen, names

    seen, names = contextvars.copy_context().run(sweep)
    assert {"app_demo_app_add_row", "run_workflow", "make_document"} <= names
    assert seen >= len(names), "the sweep found too few calls that pass today"


async def test_an_app_action_answers_a_bad_string_and_reads_a_good_one(monkeypatch) -> None:
    """An app action gets the same seam: a JSON string of its ``object``
    parameter reads, and a string that does not read gets the shape and the
    next step before the action runs. Mutation: leave app actions out of the
    floor install → MAF refuses → red."""
    import gateway.routes.apps.actions as actions

    ran: list[dict[str, Any]] = []
    tool = _floor_tools(monkeypatch)["app_demo_app_add_row"]
    assert tool._prepare_arguments({"row": '{"a": 1}', "tags": '["t"]', "title": "T",
                                    "count": 1})["row"] == {"a": 1}

    async def execute(*a: Any, **k: Any) -> dict[str, Any]:
        ran.append(dict(a[2]))
        return {"result": "done"}

    monkeypatch.setattr(actions, "execute_app_action", execute)
    result = await _floor_call(tool, {"row": _SHORT, "tags": [], "title": "T", "count": 1})
    _assert_shape_answer(result, "row")
    assert ran == []


def test_a_tool_that_reads_its_own_string_keeps_it(monkeypatch) -> None:
    """A tool whose object parameter has its own reader of a plain string keeps
    that reader with the flag on. Mutation: refuse the string before the
    check of the tool → this call is refused → red."""
    from pydantic import BeforeValidator

    def as_spec(value: Any) -> Any:
        return {"text": value} if isinstance(value, str) and value[:1] not in "{[" else value

    async def make_note(spec: dict[str, Any]) -> str:
        return "ok"

    # Real objects, not the strings of ``from __future__ import annotations``.
    make_note.__annotations__ = {
        "spec": typing.Annotated[dict[str, Any], BeforeValidator(as_spec)], "return": str}
    _flag(monkeypatch, True)
    gated = ti._gate_injected_tool(make_note)
    ti._install_floor_shapes([gated])
    tool = normalize_tools([gated])[0]
    assert tool._prepare_arguments({"spec": "plain words"}) == {"spec": {"text": "plain words"}}
    assert tool._prepare_arguments({"spec": '{"a": 1}'}) == {"spec": {"a": 1}}


def test_ask_questions_takes_the_object_and_the_string(monkeypatch) -> None:
    """A native list or object for ``questions`` becomes its JSON string, which
    the body reads. A string never changes, also one that does not parse.
    Mutation: drop ``ask_questions`` from ``STRING_PARAMS`` → MAF refuses →
    red."""
    tool = _floor_tools(monkeypatch)["ask_questions"]
    question = {"header": "Pick", "question": "Which one?"}
    as_list = tool._prepare_arguments({"questions": [question]})["questions"]
    assert json.loads(as_list) == [question]
    as_object = tool._prepare_arguments({"questions": {"questions": [question]}})["questions"]
    assert json.loads(as_object) == {"questions": [question]}
    text = '{"questions": [{"header": "Pick", "question": "Which one?"}]'  # production: short
    assert tool._prepare_arguments({"questions": text}) == {"questions": text}


def test_the_floor_schemas_are_the_same_on_and_off(monkeypatch) -> None:
    """The model reads the same tools. Mutation: put the validator in a
    ``Field`` → the schema changes → red."""
    off = {n: t.parameters() for n, t in _floor_tools(monkeypatch, on=False).items()}
    on = {n: t.parameters() for n, t in _floor_tools(monkeypatch, on=True).items()}
    assert {"make_document", "ask_questions", "app_demo_app_add_row"} <= on.keys()
    assert off == on


def test_with_the_flag_off_a_floor_tool_refuses_as_before(monkeypatch) -> None:
    """Ship dark. Mutation: install the floor shapes with the flag off → red."""
    from agent_framework._tools import _FunctionArgumentValidationError

    tool = _floor_tools(monkeypatch, on=False)["make_document"]
    with pytest.raises(_FunctionArgumentValidationError, match="valid dictionary"):
        tool._prepare_arguments({"spec": '{"format": "pdf"}'})
