"""The one guard of every pack tool (HRD-3, task 2982).

Spec: ``project-docs/specs/chat_failure_modes.md`` §4.2 B3 and B4, and §7
rules 2 and 3.

``orchestrator._tool_injection._pack_call`` builds ONE wrapper for each pack
tool, and it calls this module twice. This module holds the logic, so the
orchestrator keeps a small hook-up only.

**B4: a failure is text with a next step.** :func:`guard` turns any
``Exception`` that a pack tool raises into text that the model can act on::

    The tool failed (<kind>). Nothing changed. Next: ...

Before this guard, only a ``GatewayRefusal`` became text
(``acb_common.tool_refusals.refusals_as_text``, Projects, CRM and email).
Any other exception reached MAF, which told the model "Error: Function
failed." The guard sits OUTSIDE ``refusals_as_text``, so a tool that is
already wrapped keeps its refusal text. ``functools.wraps`` keeps
``__wrapped__``, the signature and ``__tool_risk__`` (the egress rule H-236
reads it).

"Nothing changed" must be true. A read tool (``read_only`` in its
``__tool_risk__``) cannot change anything, so it says so. Every other tool
may fail after a write, so it says: "It may have changed part of it. Check
before you retry." A tool with no risk annotation counts as a write.

The log line holds the tool name and the exception class, and nothing else.
A message of an exception can hold what a member typed.

**A read that timed out runs one more time (task 6024).**
:func:`with_second_try` wraps the call of a read tool. The tool runs one time
more when three things hold:

* its risk annotation says that it only reads, that a second call changes
  nothing more, and that it reaches nothing outside (:func:`_may_repeat`);
* the request that timed out is a GET (:func:`_late_get`). A wait for the
  member and a POST never count;
* the first try took at most :data:`SECOND_TRY_WITHIN_S`.

``_pack_call`` puts it INSIDE its own wrapper, so the notes and the marks of
one call run once. :func:`guard` adds it to a tool that has none. ⚠️ A write
never runs twice: it may have changed something before it timed out, so the
text above asks the model to check first.

**B3: an argument has the shape that its schema declares.** A model sends a
JSON object as a string, and MAF refuses it before the tool body runs
("Invalid arguments for 'studio_patch'"). It also sends a native list for a
parameter that the tool declares as ``str``. Behind the flag
``TOOL_ARG_SHAPES`` (default off, :func:`arg_shapes_enabled`):

* a string that starts with ``{`` or ``[`` becomes the object or list that
  the parameter declares (:func:`install_annotations`, for a plain function,
  and :func:`install_tool_shapes`, for a MAF ``FunctionTool``);
* a native list or object for a ``str`` parameter that the tool parses as
  JSON becomes that JSON (:data:`STRING_PARAMS`);
* a string that does not parse, or that parses to the other container,
  gets a refusal that names the parameter and its shape, never "Invalid
  arguments" (:func:`take_bad`).

A real string argument never changes: only a parameter whose declared type
is an object or a list is read, and only a string that starts with ``{`` or
``[``. The coercion runs BEFORE the pydantic validation of MAF. For a plain
function it is a validator on the annotation, so the JSON schema that the
model reads does not change.

**Every chat tool, not only a pack tool (task 6156).** The same flag and the
same reader serve two more kinds of tool:

* a platform tool of the floor (``make_document``, ``ask_questions``, an app
  action, a workflow tool). ``_tool_injection._inject_agent_tools`` calls
  :func:`install_annotations` with ``any_string=True`` on each new gate
  wrapper, in each permission mode but ``approve_all``;
* an MCP tool. ``_maf_mcp.RunScopedMCPTool`` calls :func:`install_tool_shapes`
  with ``refuse=True`` after each load of the list. The shapes come from the
  JSON schema of the server (:func:`schema_shapes`).

The body, the permission gate and the card of an MCP call all read the one
parsed value, because MAF prepares the arguments before its middleware runs.

**A string that does not read.** MAF shows the model "Error: Argument parsing
failed." and no detail, because ``include_detailed_errors`` is off. So the
text of :func:`bad_shape_text` must come from a step of ours:

* a floor tool: the check notes the parameter (:func:`take_bad`) and puts an
  empty value in its place. The gate wrapper (``_gate_injected_tool``) calls
  :func:`shape_refusal` first, and answers with the text. The body never runs;
* an MCP tool: the check notes the parameter and raises the argument error of
  MAF, so nothing takes the place of the string. ``McpPermissionGate`` reads
  the note before its card and answers with the text. The card never shows,
  and the server never gets the call. With no gate, MAF refuses the call.

A string that the tool takes today still goes to its check as it is. These
two paths never parse a string longer than :data:`MAX_JSON_CHARS`. A pack
tool parses it as before. Only the top level of the arguments is read, so a
string inside an object stays a string. Each value that the reader parses
logs ``tool_args.coerced``, with the tool name and the parameter name and no
value.

**The failure log (TOF-2c).** The guard is the capture site C1 (the
``except`` branch) and C2 (the ``take_bad`` branch) of
``tool_failure_log.md`` §4.2. Each hands ONE record to
``acb_common.failure_log.record_tool_failure``, which is off unless
``TOOL_FAILURE_LOG_ORGS`` lists the org. :func:`chat_failure_code` holds the
C1 skip rule. The capture never changes the answer, and it never raises.

Fences: ``tests/unit/test_every_pack_tool_answers_text.py``,
``tests/unit/test_tool_argument_shapes.py`` and
``tests/unit/test_failure_capture_sites.py``.
"""

from __future__ import annotations

import collections.abc
import contextvars
import functools
import json
import os
import time
import types
import typing
from collections import deque
from collections.abc import Callable, Mapping
from typing import Annotated, Any
from urllib.parse import urlsplit

from acb_common import failure_log
from acb_common._log import get_logger
from acb_common.tool_refusals import FAILED, REFUSED, GatewayRefusal

# TOF-2b: the set of built-in names is in the failure log before C1 or C2 runs
# (tool_failure_log.md §3.2 rule 1).
from acb_skills import builtin_tools as _builtin_tools  # noqa: F401

_log = get_logger("acb_skills.pack_tool_guard")

__all__ = [
    "GUARDED_ATTR",
    "MAX_JSON_CHARS",
    "REFUSAL_STATUSES",
    "SECOND_TRY_WITHIN_S",
    "STRING_PARAMS",
    "arg_shapes_enabled",
    "bad_shape_text",
    "chat_failure_code",
    "coerce_arguments",
    "failure_text",
    "guard",
    "install_annotations",
    "install_tool_shapes",
    "schema_shapes",
    "shape_of",
    "shape_problem",
    "shape_refusal",
    "take_bad",
    "unread_params",
    "with_second_try",
]

#: Marks the wrapper that :func:`guard` made. The fence reads it.
GUARDED_ATTR = "__pack_tool_guarded__"

#: Marks a tool whose call has its second try already (:func:`with_second_try`).
SECOND_TRY_ATTR = "__pack_tool_second_try__"
#: A read that took longer than this gets no second try, so two tries stay
#: far under the tool limit of the watchdog (300 s).
SECOND_TRY_WITHIN_S = 60.0

#: The tools whose ``str`` parameter holds a batch that the tool parses as
#: JSON (``json``), or as one title on each line (``lines``). A model that
#: sends a native list gets it joined here. The Projects batch tools are the
#: set of HRD-3. ``ask_questions`` reads a JSON object or list (task 6156).
#: The fence reads each body to prove the claim.
STRING_PARAMS: dict[str, dict[str, str]] = {
    "create_tasks": {"tasks": "json"},
    "update_tasks": {"changes": "json"},
    "link_tasks_batch": {"links": "json"},
    "create_tags": {"tags": "json"},
    "create_types": {"types": "json"},
    "file_tasks": {"moves": "json"},
    "add_subtasks": {"titles": "lines"},
    "ask_questions": {"questions": "json"},
}

#: The longest string that the reader parses as JSON for a floor tool or an
#: MCP tool (task 6156). A longer string is refused before ``json.loads`` sees
#: it, so one argument cannot hold the event loop. A pack tool has no limit,
#: as before.
MAX_JSON_CHARS = 200_000

_NEXT_READ = (
    "Next: tell the member that this step failed, or use a different tool. "
    "Do not call this tool again with the same arguments."
)
_NEXT_READ_LATE = (
    "Next: answer with each part that you have, and name the part that is missing. "
    "Ask the member to write again in a few minutes. You cannot start by yourself. Do not "
    "call this tool again in this answer."
)
_NEXT_WRITE = (
    "Next: read the object again with a read tool, and tell the member what "
    "you find. Do not call this tool again with the same arguments before you check."
)


def arg_shapes_enabled() -> bool:
    """THE one reader of ``TOOL_ARG_SHAPES``. Off when settings fail."""
    try:
        from acb_common import get_settings

        return bool(getattr(get_settings(), "tool_arg_shapes", False))
    except Exception:
        return False


def _risk(fn: Any) -> Mapping[str, Any]:
    """The ``__tool_risk__`` of *fn*, or of the function that it holds."""
    for obj in (fn, getattr(fn, "func", None)):
        hints = getattr(obj, "__tool_risk__", None)
        if isinstance(hints, Mapping):
            return hints
    return {}


def _read_only(fn: Any) -> bool:
    """True when *fn* says in its ``__tool_risk__`` that it only reads."""
    return _risk(fn).get("read_only") is True


def _may_repeat(fn: Any) -> bool:
    """True when a second call of *fn* is safe (task 6024). Each of the three
    marks must be there. A read that reaches outside can ask the member's
    card at each call, so it is not one."""
    risk = _risk(fn)
    return (risk.get("read_only") is True and risk.get("idempotent") is True
            and risk.get("open_world") is False)


def failure_text(exc: BaseException, *, read_only: bool) -> str:
    """The text the model reads for a tool that raised *exc*.

    Only the class of the exception shows. Its message can hold what a
    member typed, a host or a query."""
    kind = type(exc).__name__
    if read_only and _is_timeout(exc):
        return f"{FAILED}{kind}). It did not answer in time. Nothing changed. {_NEXT_READ_LATE}"
    if read_only:
        return f"{FAILED}{kind}). Nothing changed. {_NEXT_READ}"
    return (
        f"{FAILED}{kind}). It may have changed part of it. Check before you "
        f"retry. {_NEXT_WRITE}"
    )


# ── The second try of a read (task 6024) ────────────────────────────────────


def _is_timeout(exc: BaseException) -> bool:
    """True when *exc* says that something did not answer in time."""
    import httpx

    return isinstance(exc, (TimeoutError, httpx.TimeoutException))


def _late_get(exc: BaseException) -> bool:
    """True when *exc* is the timeout of a GET. Some tools that "only read"
    ask the member or send a POST, and a second one of those is not safe."""
    import httpx

    if not isinstance(exc, httpx.TimeoutException):
        return False
    try:
        return exc.request.method.upper() in ("GET", "HEAD")
    except RuntimeError:  # an error with no request
        return False


def with_second_try(fn: Any, *, name: str) -> Any:
    """*fn*, which runs one time more when it is a read tool and its first try
    timed out (module docstring). A write tool, and a tool that has its second
    try already, come back as they are."""
    if not _may_repeat(fn) or getattr(fn, SECOND_TRY_ATTR, False):
        return fn

    @functools.wraps(fn)
    async def tried(*args: Any, **kwargs: Any) -> Any:
        started = time.monotonic()
        try:
            return await fn(*args, **kwargs)
        except Exception as exc:
            if not _late_get(exc) or time.monotonic() - started > SECOND_TRY_WITHIN_S:
                raise
            _log.warning("pack_tool_guard.second_try", tool=name, error_type=type(exc).__name__)
        return await fn(*args, **kwargs)

    setattr(tried, SECOND_TRY_ATTR, True)
    return tried


# ── The shapes ──────────────────────────────────────────────────────────────


class _Unreadable:
    """What :func:`_read_string` gives for a string that does not read."""

    __slots__ = ()


_UNREADABLE = _Unreadable()

#: The bad arguments of the call that runs now, as ``(tool, param, shape)``.
#: The check of MAF copies a value, so a marker in the value would not survive
#: it. The check runs in the task of the call (MAF makes one task for each
#: tool call), so the guard of the same task reads what the check wrote.
_BAD: contextvars.ContextVar[tuple[tuple[str, str, str], ...]] = contextvars.ContextVar(
    "pack_tool_guard_bad", default=())


def _note_bad(tool: str, param: str, shape: str) -> None:
    _BAD.set((*_BAD.get(), (tool, param, shape)))


def take_bad(tool: str) -> tuple[tuple[str, str], ...]:
    """The ``(param, shape)`` pairs that the check of this call refused for
    *tool*. It clears them."""
    mine = tuple((p, s) for t, p, s in _BAD.get() if t == tool)
    if _BAD.get():
        _BAD.set(tuple(row for row in _BAD.get() if row[0] != tool))
    return mine


def _empty(shape: str) -> Any:
    return {} if shape == "object" else []


def bad_shape_text(param: str, shape: str) -> str:
    """The refusal for a *param* that does not read as *shape*.

    The first line names the shape. The second line is the next step. A model
    that sends an object as a string in quotes often drops a closing bracket
    (task 6156), so the next step asks for the value itself."""
    what = "a JSON object" if shape == "object" else "a JSON list"
    return (
        f"{REFUSED} {param} must be {what}, and the text that you sent does not read "
        f"as {what}.\nNext: send {param} as {what} itself, not as a string in quotes. "
        f"Close each bracket that you open, and call the tool once more."
    )


def shape_problem(tool: str, arguments: Mapping[str, Any]) -> tuple[str, str] | None:
    """The ``(param, shape)`` that the check of this call of a floor tool did
    not read, or None (task 6156).

    It reads the notes of the check (:func:`take_bad`). A note counts only
    when *arguments* holds the empty value that the check put in place of the
    string, so a note of another call can never refuse this one. MAF runs each
    tool call in a task of its own, so that is a second lock, not the first.
    With a match, the notes of *tool* are cleared. With none, they stay: the
    check of an MCP tool keeps the string, and ``McpPermissionGate`` reads its
    note later."""
    notes = take_bad(tool)
    for param, shape in notes:
        value = arguments.get(param)
        if isinstance(value, (dict, list)) and not value and value == _empty(shape):
            return param, shape
    for param, shape in notes:
        _note_bad(tool, param, shape)
    return None


def shape_refusal(tool: str, arguments: Mapping[str, Any]) -> str | None:
    """The refusal of this call of a floor tool, or None (task 6156).

    The gate wrapper of a floor tool calls it first, before any card or body
    (:func:`shape_problem`)."""
    problem = shape_problem(tool, arguments)
    return None if problem is None else bad_shape_text(*problem)


def unread_params(check: Callable[[], Any]) -> tuple[Any, tuple[str, ...]]:
    """Run *check*, a pydantic check of one call, and give its result and the
    parameters that it did not read (task 6156).

    A floor check puts an empty value in place of a string that does not
    read, so the check passes, and only its note says so. A reader of the
    check alone (the dry-run door) asks here. It runs in a context of its own,
    so a note of the caller's call is never touched. An error of *check*
    rises as it is."""
    def run() -> tuple[Any, tuple[str, ...]]:
        _BAD.set(())
        out = check()
        return out, tuple(param for _tool, param, _shape in _BAD.get())

    return contextvars.copy_context().run(run)


def _note_coerced(tool: str, param: str) -> None:
    """Log one value that the reader changed (task 6156). The names only: a
    value can hold what a member typed."""
    _log.info("tool_args.coerced", tool=tool, param=param)


def schema_shapes(schema: Any) -> dict[str, str]:
    """The object and list parameters of a JSON *schema*, by name (task 6156).

    This is the schema that an MCP server gives, which MAF checks with
    ``_validate_arguments_against_schema``. Only the top level counts. A
    property counts when its ``type`` is ``object`` or ``array``, or a list of
    types that holds one of the two and ``null`` at most. ``anyOf``, ``$ref``
    and a property with no ``type`` give nothing, because MAF does not refuse
    a string there. So the reader touches only a value that MAF refuses today."""
    props = schema.get("properties") if isinstance(schema, Mapping) else None
    if not isinstance(props, Mapping):
        return {}
    out: dict[str, str] = {}
    for name, prop in props.items():
        if not isinstance(prop, Mapping):
            continue
        kind = prop.get("type")
        if isinstance(kind, list):
            kinds = {k for k in kind if isinstance(k, str)} - {"null"}
            kind = next(iter(kinds)) if len(kinds) == 1 else None
        if kind in ("object", "array"):
            out[str(name)] = kind
    return out


_ARRAYS = (list, tuple, set, frozenset)
_ARRAY_ABCS = (collections.abc.Sequence, collections.abc.Set)
_OBJECT_ABCS = (collections.abc.Mapping,)


def _strip(hint: Any) -> Any:
    while typing.get_origin(hint) is Annotated:
        hint = typing.get_args(hint)[0]
    return hint


def shape_of(hint: Any) -> str | None:
    """``"object"`` or ``"array"`` for a type hint that declares one, else None.

    ``X | None`` counts as X. A union of two kinds, ``str``, ``Any`` and every
    scalar give None, so such a parameter is never touched."""
    hint = _strip(hint)
    origin = typing.get_origin(hint)
    if origin is typing.Union or origin is types.UnionType:
        kept = [a for a in typing.get_args(hint) if a is not type(None)]
        return shape_of(kept[0]) if len(kept) == 1 else None
    base = origin or hint
    if not isinstance(base, type) or base is str or base is bytes:
        return None
    if issubclass(base, _OBJECT_ABCS):
        return "object"
    if issubclass(base, _ARRAYS + _ARRAY_ABCS):
        return "array"
    return None


def _read_string(param: str, text: str, shape: str, *, bounded: bool = False) -> Any:
    """The object or list in *text*, or the marker, or *text* itself.

    Only a string that starts with ``{`` or ``[`` is read. Any other string
    comes back as it is, so MAF refuses it as before. With *bounded* (a floor
    tool or an MCP tool, task 6156), a string longer than
    :data:`MAX_JSON_CHARS` is never parsed: it gives the marker. A pack tool
    reads it as before. The parse is strict, as ``json.loads`` is by default:
    a raw new line inside a JSON string does not read."""
    if bounded and len(text) > MAX_JSON_CHARS:
        return _UNREADABLE
    body = text.strip()
    if not body.startswith(("{", "[")):
        return text
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError):
        return _UNREADABLE
    want = dict if shape == "object" else list
    return parsed if isinstance(parsed, want) else _UNREADABLE


def _join(value: Any, mode: str) -> Any:
    """A native list or object as the string of a ``str`` parameter, or
    *value* itself when it is no list or object."""
    if not isinstance(value, (list, tuple, dict)):
        return value
    if mode == "lines":
        if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
            return "\n".join(v.strip() for v in value)
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return value


def coerce_arguments(
    arguments: Any, shapes: Mapping[str, str], strings: Mapping[str, str] | None = None,
    *, tool: str = "", bounded: bool = False,
) -> Any:
    """*arguments* with each parameter in *shapes* read as its shape, and each
    parameter in *strings* joined. Other arguments stay as they are.

    A string that cannot be read stays an ``_UNREADABLE`` sentinel, and the
    caller decides what to do with it. Each value that changed logs
    ``tool_args.coerced`` for *tool*. *bounded* is :func:`_read_string`'s."""
    if not isinstance(arguments, Mapping):
        return arguments
    out = dict(arguments)
    for name, shape in shapes.items():
        if isinstance(out.get(name), str):
            out[name] = _read_string(name, out[name], shape, bounded=bounded)
            if not isinstance(out[name], (str, _Unreadable)):
                _note_coerced(tool, name)
    for name, mode in (strings or {}).items():
        if name in out:
            joined = _join(out[name], mode)
            if joined is not out[name]:
                _note_coerced(tool, name)
            out[name] = joined
    return out


def _validator(tool: str, param: str, shape: str, *, any_string: bool = False) -> Any:
    """The reading validator of one object or list parameter.

    *any_string* is for a floor tool (task 6156), whose gate wrapper calls
    :func:`shape_refusal` first. A string that does not read goes to the
    check of the tool as it is, so a call that passes today still passes.
    When that check fails, the parameter is noted and an empty value takes its
    place, so the gate wrapper answers with :func:`bad_shape_text`. It counts
    for each string, not only one that starts with a bracket, and a string
    over :data:`MAX_JSON_CHARS` is not parsed."""
    from pydantic import ValidationError, WrapValidator

    def read(value: Any, handler: Any) -> Any:
        if isinstance(value, str):
            got = _read_string(param, value, shape, bounded=any_string)
            if any_string and isinstance(got, (str, _Unreadable)):
                try:
                    return handler(value)  # a string that the tool takes today
                except ValidationError:
                    pass
                _note_bad(tool, param, shape)
                return _empty(shape)
            if got is _UNREADABLE:
                # The guard answers with text. The tool body never runs.
                _note_bad(tool, param, shape)
                return _empty(shape)
            if not isinstance(got, str):
                _note_coerced(tool, param)
            value = got
        return handler(value)

    return WrapValidator(read)


def _join_validator(tool: str, param: str, mode: str) -> Any:
    """The validator of a ``str`` parameter in :data:`STRING_PARAMS`: a native
    list or object becomes its string (task 6156). A string never changes."""
    from pydantic import WrapValidator

    def join(value: Any, handler: Any) -> Any:
        if not isinstance(value, str):
            joined = _join(value, mode)
            if isinstance(joined, str):
                _note_coerced(tool, param)
                value = joined
        return handler(value)

    return WrapValidator(join)


def _described(hint: Any) -> tuple[Any, list[Any]]:
    """The base type of *hint* and its extras. MAF turns a string extra into
    a field description, so it is turned here, before a validator joins it."""
    from pydantic import Field

    if typing.get_origin(hint) is not Annotated:
        return hint, []
    base, *extras = typing.get_args(hint)
    return base, [Field(description=e) if isinstance(e, str) else e for e in extras]


def install_annotations(wrapper: Any, tool: str, *, any_string: bool = False) -> int:
    """Put a reading validator on each object or list parameter of *wrapper*.

    MAF builds its input model from ``typing.get_type_hints(wrapper)``, which
    reads the ``__annotations__`` of the wrapper. A ``WrapValidator`` in
    ``Annotated`` runs inside the pydantic check, and it leaves the JSON
    schema as it was. A ``str`` parameter of *tool* in :data:`STRING_PARAMS`
    gets the joining validator. Returns the number of parameters it changed.
    A hint that does not resolve changes nothing.

    *wrapper* must be a function that this caller owns, because its
    annotations change. *any_string* is for a floor tool, whose wrapper calls
    :func:`shape_refusal` before its body (:func:`_validator`)."""
    try:
        hints = typing.get_type_hints(wrapper, include_extras=True)
    except Exception as exc:
        _log.info("pack_tool_guard.hints_unread", tool=getattr(wrapper, "__name__", ""),
                  error_type=type(exc).__name__)
        return 0
    notes = dict(getattr(wrapper, "__annotations__", {}))
    strings = STRING_PARAMS.get(tool, {})
    changed = 0
    for param, hint in hints.items():
        if param == "return":
            continue
        shape = shape_of(hint)
        if shape is not None:
            check = _validator(tool, param, shape, any_string=any_string)
        elif param in strings and _strip(hint) is str:
            check = _join_validator(tool, param, strings[param])
        else:
            continue
        base, extras = _described(hint)
        notes[param] = Annotated[(base, *extras, check)]  # type: ignore[misc]
        changed += 1
    if changed:
        wrapper.__annotations__ = notes
    return changed


#: Marks a ``FunctionTool`` that :func:`install_tool_shapes` changed, with its
#: ``id``. A copy (``copy.copy``) holds another id, so it is changed again.
SHAPES_ATTR = "__tool_arg_shapes__"


def _tool_shapes(tool: Any) -> tuple[dict[str, str], dict[str, str]]:
    """The object and list parameters of *tool*, and its joined ``str``
    parameters. A tool with a pydantic input model reads its annotations. A
    tool with a JSON schema (an MCP tool) reads the schema (task 6156)."""
    model = getattr(tool, "input_model", None)
    fields = getattr(model, "model_fields", None)
    if fields and not getattr(tool, "_schema_supplied", False):
        shapes = {name: shape for name, info in fields.items()
                  if (shape := shape_of(info.annotation)) is not None}
        strings = {
            p: mode for p, mode in STRING_PARAMS.get(str(getattr(tool, "name", "")), {}).items()
            if p in fields and _strip(fields[p].annotation) is str
        }
        return shapes, strings
    if not getattr(tool, "_schema_supplied", False):
        return {}, {}
    try:
        return schema_shapes(tool.parameters()), {}
    except Exception as exc:  # a schema that does not read changes nothing
        _log.info("pack_tool_guard.schema_unread", tool=str(getattr(tool, "name", "")),
                  error_type=type(exc).__name__)
        return {}, {}


def install_tool_shapes(tool: Any, *, refuse: bool = False) -> int:
    """Read the arguments of a MAF ``FunctionTool`` before MAF checks them.

    *tool* must be a copy that this caller owns. The method
    ``_prepare_arguments`` is the one place where MAF validates, so the
    instance gets a version that reads first. A string that does not read is
    noted (:func:`take_bad`) and replaced by an empty value, so the check
    passes. The guard then refuses the call before the body runs. Returns the
    number of parameters it watches.

    *refuse* is for an MCP tool (task 6156), whose ``McpPermissionGate``
    reads the notes before its card. A string that does not read, or that is
    no JSON at all, goes to the check of MAF as it is, so a call that passes
    today still passes. When that check fails, the parameter is noted, and
    MAF's own argument error rises as before. Nothing takes the place of the
    string, so the outside server never gets an empty value, also with no
    gate. A string over :data:`MAX_JSON_CHARS` is not parsed. A second call
    on the same object changes nothing (:data:`SHAPES_ATTR`)."""
    if getattr(tool, "__dict__", {}).get(SHAPES_ATTR) == id(tool):
        return 0
    shapes, strings = _tool_shapes(tool)
    if not shapes and not strings:
        return 0
    original = tool._prepare_arguments

    label = str(getattr(tool, "name", ""))

    def prepare(arguments: Any) -> Any:
        take_bad(label)  # a failed check of an earlier call leaves nothing behind
        given = coerce_arguments(arguments, shapes, strings, tool=label, bounded=refuse)
        if not isinstance(given, Mapping):
            return original(arguments)
        if refuse:
            unread = [k for k, v in given.items()
                      if k in shapes and isinstance(v, (str, _Unreadable))]
            if unread:
                for key in unread:
                    _note_bad(label, key, shapes[key])
                # The check of today, on the raw value. MAF's own argument
                # error rises from it, and the gate answers with the note.
                prepared = original(arguments)
                take_bad(label)  # it passed: no note stays
                return prepared
        clean = dict(given)
        for key, value in given.items():
            if key not in shapes:
                continue
            if value is _UNREADABLE:
                _note_bad(label, key, shapes[key])
                clean[key] = _empty(shapes[key])
        return original(clean)

    tool._prepare_arguments = prepare
    tool.__dict__[SHAPES_ATTR] = id(tool)
    return len(shapes) + len(strings)


# ── The capture of a failure (TOF-2c, C1 and C2) ───────────────────────────
#
# Spec: ``tool_failure_log.md`` §4.1 and §4.2. Fence:
# ``tests/unit/test_failure_capture_sites.py``. The capture never changes
# what the guard answers, and it never raises into the tool call.

#: The statuses of §4.1: each is an answer, not a failure.
REFUSAL_STATUSES = frozenset({400, 403, 404, 409, 412, 422, 429, 503})
_WALK_MAX = 64


def _chain(exc: BaseException) -> list[BaseException]:
    """*exc*, then its groups, causes and contexts, once each, outer first.

    It follows ``__context__`` too, as ``mcp_tools._causes`` does. So a
    ``KeyError`` that a handler of a gateway 500 raised still shows the 500."""
    seen: list[BaseException] = []
    queue: deque[BaseException | None] = deque([exc])
    while queue and len(seen) < _WALK_MAX:
        cur = queue.popleft()
        if cur is None or any(cur is s for s in seen):
            continue
        seen.append(cur)
        if isinstance(cur, BaseExceptionGroup):
            queue.extend(cur.exceptions)
        queue.extend((cur.__cause__, cur.__context__))
    return seen


def _gateway_host() -> str:
    """The host of ``GATEWAY_URL``, with the default of the pack transports."""
    url = os.environ.get("GATEWAY_URL", "http://localhost:8080")
    return (urlsplit(url).hostname or "").lower()


def _host_of(exc: BaseException) -> str | None:
    """The host of the request of an httpx error, or None. It reads no text."""
    try:
        return str(exc.request.url.host or "").lower()  # type: ignore[attr-defined]
    except Exception:  # an error with no request
        return None


def _code_for_status(status: int) -> str | None:
    """The code of a status of the gateway (§4.2, the C1 skip rule)."""
    if status in REFUSAL_STATUSES or status >= 500:
        # A refusal is an answer. D1 or D2 writes a 5xx at the gateway.
        return None
    if status == 401:
        return "auth_401"
    return "exception"


def chat_failure_code(exc: BaseException) -> str | None:
    """The ``error_code`` of C1 for *exc*, or None to write nothing.

    The walk reads one number from the chain: classes, numbers and hosts,
    never a message. The first item that names a status or a transport
    error decides.

    * ``GatewayRefusal.status`` is the gateway's. With no status, it is a
      refusal of our own client, an answer, so it writes nothing.
    * ``httpx.HTTPStatusError`` is the gateway's only when its host is the
      host of ``GATEWAY_URL``. Any other host answered, so it writes nothing.
    * ``httpx.TransportError`` gives ``gateway_unreachable`` for the gateway
      host and ``outside_unreachable`` for any other host.
    * With none of these in the chain, the code is ``exception``.
    """
    import httpx

    gateway = None
    for item in _chain(exc):
        if isinstance(item, GatewayRefusal):
            status = item.status
            return _code_for_status(status) if isinstance(status, int) else None
        if isinstance(item, httpx.HTTPStatusError):
            gateway = _gateway_host() if gateway is None else gateway
            if _host_of(item) != gateway:
                return None
            try:
                status = int(item.response.status_code)
            except Exception:
                return "exception"
            return _code_for_status(status)
        if isinstance(item, httpx.TransportError):
            gateway = _gateway_host() if gateway is None else gateway
            host = _host_of(item)
            return "gateway_unreachable" if host == gateway else "outside_unreachable"
    return "exception"


def _record(exc: BaseException | None, tool: str) -> None:
    """Hand one failure to the one writer. Never raises.

    With *exc*, the code is :func:`chat_failure_code` (C1). With no
    exception, the code is ``bad_arguments`` (C2)."""
    try:
        code = chat_failure_code(exc) if exc is not None else "bad_arguments"
        if code is None:
            return
        failure_log.record_tool_failure(
            exc, source="chat_tool", error_code=code, tool=tool, **failure_log.run_fields())
    except Exception as err:  # the class only: the tool answers as before
        _log.debug("pack_tool_guard.capture_failed", error_type=type(err).__name__)


# ── The wrapper ─────────────────────────────────────────────────────────────


def guard(fn: Any, *, name: str, shapes: bool = False) -> Any:
    """*fn* (an async pack tool), answering a failure as text.

    The wrapper keeps the name, the docstring, the signature,
    ``__tool_risk__`` and ``__wrapped__`` (``functools.wraps``), so the
    wrapper below it stays reachable. *shapes* installs the reading
    validators (:func:`install_annotations`) and so is ``arg_shapes_enabled()``
    of the caller. A call with a string that did not read (:func:`take_bad`)
    gets the refusal of :func:`bad_shape_text` and runs nothing. A read that
    timed out runs one more time (:func:`with_second_try`).

    ``asyncio.CancelledError`` and the other ``BaseException`` kinds still
    propagate, so a stopped run stops, and they write no failure record.
    Each branch that answers a failure records it once (C1, C2)."""
    read_only = _read_only(fn)
    run = with_second_try(fn, name=name)

    @functools.wraps(fn)
    async def guarded(*args: Any, **kwargs: Any) -> Any:
        bad = take_bad(name)
        if bad:
            _record(None, name)  # C2 (TOF-2c)
            return bad_shape_text(*bad[0])
        try:
            return await run(*args, **kwargs)
        except Exception as exc:
            _log.warning("pack_tool_guard.failed", tool=name, error_type=type(exc).__name__)
            _record(exc, name)  # C1 (TOF-2c), inside the except: the traceback is there
            return failure_text(exc, read_only=read_only)

    setattr(guarded, GUARDED_ATTR, True)
    if shapes:
        install_annotations(guarded, name)
    return guarded


# ── A tool that refuses an argument it does not declare (task 6794) ─────────


def strict_tool(fn: Any) -> Any:
    """*fn* as a MAF tool that answers an unknown argument by name and runs nothing.

    MAF drops an argument that a tool does not declare, in silence. For a tool
    whose one argument makes the call safe, a wrong name for it (``safe_test`` for
    ``safe``) then gives the unsafe act. The input model forbids an extra key, as
    the ``_StrictTool`` of ``agent-projects`` does, so MAF keeps the raw arguments
    for :meth:`invoke`. The function, its name and its description stay as they are.
    Fence: ``tests/unit/test_studio_workflow_acts.py``."""
    from agent_framework import SKIP_PARSING, Content, FunctionTool
    from pydantic import ConfigDict

    class _Strict(FunctionTool):
        async def invoke(self, *, arguments: Any = None, context: Any = None,
                         skip_parsing: bool = False, **kwargs: Any) -> Any:
            given = arguments if arguments is not None else getattr(context, "arguments", None)
            known = list(model.model_fields)
            extra = sorted(str(k) for k in given if k not in known) if isinstance(
                given, Mapping) else []
            if extra:
                text = (f"{self.name} has no argument {', '.join(extra)[:200]}. It has: "
                        f"{', '.join(known)}. Nothing ran.")
                skip = skip_parsing or self.result_parser is SKIP_PARSING
                return text if skip else [Content.from_text(text)]
            parent: Any = super()  # the overloads of MAF take no plain bool
            return await parent.invoke(arguments=arguments, context=context,
                                       skip_parsing=skip_parsing, **kwargs)

    name, about = fn.__name__, fn.__doc__ or ""
    base: Any = FunctionTool(name=name, description=about, func=fn).input_model
    model: Any = type(base.__name__, (base,), {"model_config": ConfigDict(extra="forbid"),
                                         "__module__": base.__module__})
                                              return _Strict(name=name, description=about, func=fn, input_model=model)
