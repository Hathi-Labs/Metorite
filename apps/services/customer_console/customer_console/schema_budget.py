"""The schema budget of the AI Router (task 4367).

Spec: ``project-docs/specs/customer_console.md`` §4.2.

**The fault.** litellm 1.103.0 copies the target of each ``$ref`` into a tool
schema before it sends the schema to Gemini, Vertex or Bedrock. On those paths
it sets no size limit. A chain of ``$defs`` where each entry holds two
``$ref`` to the next entry grows as 2^n. At n=30 a request of about 3 KB
grows until the memory runs out, on the serving loop of every tenant.

**The rule.** :func:`budget_rule` adds the expanded JSON size of each tool
schema and each response schema of one request. Above :data:`CAP_BYTES` it
returns :data:`RULE`, and the caller refuses the request. ``main.chat_completions``
answers 400 before any gate or provider call. ``vertex_identity.signed_call``
raises ``VertexRefused``. The two callers use this ONE function.

**The count follows litellm's rules.** litellm pops the ``$defs`` of the root
and resolves a ``$ref`` by its last path segment. A ``$ref`` that is already
on the path of resolutions stays as written, so a cycle stops. An unknown
``$ref`` stays as written. The count never expands the schema. A definition
that reaches no cycle keeps one size for all paths, so the 2^n chain costs
n steps. The path of resolutions is one shared set, so the memory stays in
proportion to the depth. Each step counts at least one byte, and the count
stops when the sum passes the cap, so the work is bound by the cap.

**A definitions table inside the schema.** A ``$defs`` or ``definitions``
table that is not the ``$defs`` of the root stays in the tree. litellm then
writes resolved copies into the table entries while it reads them, and a
later copy takes the grown entry. That growth depends on the order of the
walk, so no size per definition can bound it. For such a schema the count
runs litellm's own ``unpack_defs`` on a copy, with litellm's byte budget set
to two times the limit. The work stays in proportion to the cap.
Pydantic v2 schemas keep their definitions at the root, so they take the
fast count.

**The trade-off.** A large tool tree from OpenAPI that expands to about 1 MB
is now refused. So is a request to Anthropic between 1 MB and 10 MB, which
passes litellm's own 10 MB budget today. That change is intended. One cap
for every vendor keeps the serving loop safe on each path.

**The guarantee.** The count is never below the length of ``json.dumps`` of
the schema after the real ``unpack_defs``. ``tests/unit/test_router_schema_budget.py``
checks this on generated graphs, with litellm as the oracle.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Iterator, Mapping
from typing import Any

__all__ = [
    "CAP_BYTES",
    "RULE",
    "budget_rule",
    "expanded_size",
    "request_size",
]

#: The most expanded JSON bytes that one request may send in schemas: the
#: sum over each tool's ``parameters`` and each response schema.
#: A real tool schema is under 100 KB. litellm's own 10 MB default holds the
#: serving loop for seconds, so the cap sits ten times below it.
CAP_BYTES = 1_000_000

#: The litellm byte budget for a schema with a definitions table inside it,
#: as a factor of the limit. litellm counts a number as 24 bytes, so its
#: estimate can be above the real size. The factor 2 keeps most such schemas
#: from a false refusal, and the work stays in proportion to the cap.
_FALLBACK_FACTOR = 2

#: The text of the refusal. OUR words, and no part of the request.
RULE = (
    "the tool and response schemas are too large when each $ref is "
    f"resolved: the limit is {CAP_BYTES:,} bytes of JSON for one request"
)

_DEF_KEYS = ("$defs", "definitions")


class _Over(Exception):
    """The count passed its limit. Only this module raises and catches it."""


# ── The JSON size of a value, with no resolution ─────────────────────────────


def _text_size(text: str) -> int:
    """``len(json.dumps(text))``. Plain ASCII text skips the encoder."""
    if text.isascii() and text.isprintable():
        return len(text) + 2 + text.count('"') + text.count("\\")
    return len(json.dumps(text))


def _scalar_size(value: Any) -> int:
    if isinstance(value, str):
        return _text_size(value)
    return len(json.dumps(value, default=str))


def _key_size(key: Any) -> int:
    """The length of *key* as ``json.dumps`` writes it in an object."""
    if isinstance(key, str):
        return _text_size(key)
    return _text_size(json.dumps(key, default=str))


def _frame_size(node: Mapping[Any, Any] | list[Any]) -> int:
    """The bytes of an object or a list other than its values.

    ``json.dumps`` writes ``{"k": v, "k2": v2}``: two brackets, a ``": "``
    after each key and a ``", "`` between two entries.
    """
    count = len(node)
    size = 2 + 2 * max(count - 1, 0)
    if isinstance(node, Mapping):
        size += sum(_key_size(k) + 2 for k in node)
    return size


def _children(node: Any) -> Iterator[Any]:
    if isinstance(node, Mapping):
        return iter(node.values())
    return iter(node)


def _json_size(node: Any, limit: int) -> int:
    """``len(json.dumps(node))``, with no stack limit. Raises :class:`_Over`."""
    total = 0
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, (Mapping, list, tuple)):
            total += _frame_size(item if isinstance(item, Mapping) else list(item))
            stack.extend(_children(item))
        else:
            total += _scalar_size(item)
        if total > limit:
            raise _Over
    return total


# ── The fast count: definitions at the root only ─────────────────────────────


_PLAIN = "plain"
_INNER_TABLE = "inner table"
_CYCLE = "cycle"


def _shape(schema: Mapping[str, Any]) -> str:
    """:data:`_PLAIN`, :data:`_INNER_TABLE` or :data:`_CYCLE`.

    An inner table is a ``$defs`` or ``definitions`` key in any object, except
    the ``$defs`` of the root, which litellm pops. litellm keeps such a table
    live. A root ``$defs`` that is not an object counts too, because litellm
    then fails in its own way. A cycle of Python objects cannot come from
    JSON, and ``json.dumps`` cannot send it, so the count refuses it.
    """
    root_defs = schema.get("$defs")
    inner = root_defs is not None and not isinstance(root_defs, Mapping)
    # An explicit DFS with an on-path set, so a cycle is found and a shared
    # object that is not a cycle is read once.
    on_path: set[int] = set()
    done: set[int] = set()
    stack: list[tuple[Any, bool]] = [(schema, False)]
    while stack:
        node, leaving = stack.pop()
        if not isinstance(node, (Mapping, list, tuple)):
            continue
        ident = id(node)
        if leaving:
            on_path.discard(ident)
            done.add(ident)
            continue
        if ident in on_path:
            return _CYCLE
        if ident in done:
            continue
        if isinstance(node, Mapping):
            keys = ("definitions",) if node is schema else _DEF_KEYS
            inner = inner or any(k in node for k in keys)
        on_path.add(ident)
        stack.append((node, True))
        stack.extend((child, False) for child in _children(node))
    return _INNER_TABLE if inner else _PLAIN


def _ref_name(node: Mapping[str, Any]) -> str | None:
    """The definition name of a ``$ref`` the way litellm reads it, or None.

    litellm splits the value on ``/`` and keeps the last part. A value that is
    not text makes litellm fail, so nothing is copied for it.
    """
    ref = node["$ref"]
    return ref.split("/")[-1] if isinstance(ref, str) else None


def _ref_targets(node: Any, defs: Mapping[str, Any]) -> set[str]:
    """Each definition name that a ``$ref`` anywhere inside *node* names."""
    found: set[str] = set()
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, Mapping):
            ref = item.get("$ref")
            if isinstance(ref, str) and ref.split("/")[-1] in defs:
                found.add(ref.split("/")[-1])
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            stack.extend(item)
    return found


def _names_that_reach_a_cycle(
    defs: Mapping[str, Any],
) -> tuple[set[str], dict[str, list[str]]]:
    """The definitions from which a cycle of ``$ref`` can be reached.

    The expansion of any other definition has no ``$ref`` that a path can
    cut, so its size does not depend on the path. The edges can be too many,
    never too few: an extra edge only costs a memo hit. Tarjan's method,
    without recursion. The second answer gives the members of the cycle
    component of each name that is on a cycle.
    """
    edges = {name: sorted(_ref_targets(body, defs)) for name, body in defs.items()}
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    order: list[str] = []
    component: dict[str, int] = {}
    components: list[list[str]] = []
    for start in edges:
        if start in index:
            continue
        work: list[tuple[str, int]] = [(start, 0)]
        while work:
            name, position = work.pop()
            if position == 0:
                index[name] = low[name] = len(index)
                order.append(name)
                on_stack.add(name)
            nexts = edges[name]
            if position < len(nexts):
                work.append((name, position + 1))
                child = nexts[position]
                if child not in index:
                    work.append((child, 0))
                elif child in on_stack:
                    low[name] = min(low[name], index[child])
                continue
            if low[name] == index[name]:
                members: list[str] = []
                while True:
                    member = order.pop()
                    on_stack.discard(member)
                    component[member] = len(components)
                    members.append(member)
                    if member == name:
                        break
                components.append(members)
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[name])
    # Tarjan closes a component after each component it reaches, so one pass
    # in that order settles each component.
    reaches = [False] * len(components)
    for number, members in enumerate(components):
        cyclic = len(members) > 1 or members[0] in edges[members[0]]
        reaches[number] = cyclic or any(
            reaches[component[child]] for m in members for child in edges[m]
            if component[child] != number
        )
    members_of = {m: members for members in components for m in members}
    return {name for name in edges if reaches[component[name]]}, members_of


#: A cycle component up to this size keeps sizes in the memo. Its key holds
#: the members of the component on the path, so a key has 8 names at most.
_SMALL_COMPONENT = 8

#: The most memo sizes kept for names on a cycle. Past it the count goes on
#: with no memo: the work stays bound by the cap (see :meth:`_FastCount.size`).
_CYCLIC_MEMO_MAX = 32_768


class _FastCount:
    """The expanded size when the only table is the ``$defs`` of the root.

    The definitions do not change while litellm walks. So the size of a
    definition D depends only on the names of the path above D that D can
    reach. Those names are on a cycle with D.

    * A name that reaches no cycle has one size for every path. It keeps one
      memo entry, keyed by the name.
    * A name on a small cycle component keeps one entry for each set of
      component members on the path.
    * A name on a large component keeps no entry.

    The path of resolutions is ONE set, :attr:`path`, that the walk adds to
    and takes from. No frame holds a copy of it, so the memory stays in
    proportion to the depth of the walk.
    """

    def __init__(self, defs: Mapping[str, Any], limit: int) -> None:
        self.defs = defs
        self.limit = limit
        #: Bytes counted so far. The walk credits each byte once, when it
        #: makes it, so this is the size of the expansion up to now.
        self.spent = 0
        self.memo: dict[Any, int] = {}
        self.cyclic_memo = 0
        self.literal: dict[int, int] = {}
        #: The names of the resolutions above the current node.
        self.path: set[str] = set()
        self.cyclic, self.members_of = _names_that_reach_a_cycle(defs)

    def _credit(self, size: int) -> None:
        self.spent += size
        if self.spent > self.limit:
            raise _Over

    def _literal(self, node: Any) -> int:
        """The size of a node that litellm leaves as it is."""
        ident = id(node)
        if ident not in self.literal:
            self.literal[ident] = _json_size(node, self.limit)
        return self.literal[ident]

    def _key(self, name: str) -> Any:
        """The memo key of *name* on the current path, or None for no memo."""
        if name not in self.cyclic:
            return name
        members = self.members_of[name]
        if len(members) > _SMALL_COMPONENT or self.cyclic_memo >= _CYCLIC_MEMO_MAX:
            return None
        return (name, frozenset(m for m in members if m in self.path))

    def size(self, root: Any) -> int:
        """The size of *root* after resolution. Raises :class:`_Over`.

        An explicit stack, not recursion: a long chain of definitions must not
        meet the stack limit of Python. A ``node`` frame is one object or
        list, with its children still to read. A ``ref`` frame is one resolved
        ``$ref``. When it closes, the bytes counted since it opened are the
        size of its definition on this path.

        **The work is bound by the cap.** Each step credits at least one byte
        to :attr:`spent`: a bracket pair, a scalar, a literal or a memo size.
        The walk stops when :attr:`spent` passes the limit, so it takes at
        most about ``limit`` steps, with or without a memo hit.
        """
        stack: list[tuple[Any, ...]] = []
        self._enter(root, stack)
        while stack:
            frame = stack[-1]
            if frame[0] == "ref":
                stack.pop()
                _, name, key, opened = frame
                self.path.discard(name)
                if key is not None:
                    self.memo[key] = self.spent - opened
                    self.cyclic_memo += isinstance(key, tuple)
                continue
            child = next(frame[1], _END)
            if child is _END:
                stack.pop()
            else:
                self._enter(child, stack)
        return self.spent

    def _enter(self, node: Any, stack: list[tuple[Any, ...]]) -> None:
        """Credit a leaf, or push the frames for *node*.

        A ``$ref`` node becomes its definition, and its name joins the path.
        The loop follows a definition that is itself a ``$ref``, as litellm
        does. A ``$ref`` already on the path stays as written.
        """
        while isinstance(node, Mapping) and "$ref" in node:
            name = _ref_name(node)
            target = self.defs.get(name) if name is not None else None
            if name is None or name in self.path or not isinstance(target, Mapping):
                self._credit(self._literal(node))
                return
            key = self._key(name)
            if key is not None and key in self.memo:
                self._credit(self.memo[key])
                return
            stack.append(("ref", name, key, self.spent))
            self.path.add(name)
            node = target
        if isinstance(node, (Mapping, list, tuple)):
            items = node if isinstance(node, Mapping) else list(node)
            self._credit(_frame_size(items))
            stack.append(("node", _children(items)))
            return
        self._credit(_scalar_size(node))


#: The end of a children iterator.
_END: Any = object()


# ── The count of one schema, and of one request ──────────────────────────────


def _litellm_size(schema: Mapping[str, Any], limit: int) -> int:
    """The size after litellm's own ``unpack_defs``, on a copy, with its budget."""
    from litellm.litellm_core_utils.prompt_templates.common_utils import unpack_defs

    work = copy.deepcopy(dict(schema))
    defs = work.pop("$defs", {})
    try:
        unpack_defs(work, defs, max_inlined_bytes=_FALLBACK_FACTOR * limit)
    except ValueError:
        raise _Over from None
    except Exception:
        # litellm fails on this schema in the same place on the real path, so
        # the real path sends nothing. The literal size is the honest count.
        return _json_size(schema, limit)
    return _json_size(work, limit)


def _size(schema: Any, limit: int) -> int:
    if not isinstance(schema, Mapping):
        return _json_size(schema, limit)
    shape = _shape(schema)
    if shape == _CYCLE:
        raise _Over
    if shape == _INNER_TABLE:
        return _litellm_size(schema, limit)
    defs = schema.get("$defs") or {}
    body = {k: v for k, v in schema.items() if k != "$defs"}
    return _FastCount(defs, limit).size(body)


def expanded_size(schema: Any, limit: int = CAP_BYTES) -> int:
    """The JSON size of *schema* after litellm resolves each ``$ref``.

    The answer is exact while it is at most *limit*. Past *limit* the count
    stops, and the answer is ``limit + 1``.
    """
    try:
        return _size(schema, limit)
    except _Over:
        return limit + 1


def _schemas(tools: Any, response_format: Any) -> Iterator[Any]:
    """Each schema of a request that litellm can expand.

    A tool's ``function.parameters`` (OpenAI shape) or ``input_schema``
    (Anthropic shape). A response format's ``json_schema.schema`` or
    ``response_schema``, which may be a list of schemas.
    """
    for tool in tools if isinstance(tools, (list, tuple)) else ():
        if not isinstance(tool, Mapping):
            continue
        function = tool.get("function")
        if isinstance(function, Mapping) and "parameters" in function:
            yield function["parameters"]
        if "input_schema" in tool:
            yield tool["input_schema"]
    if isinstance(response_format, Mapping):
        wrapper = response_format.get("json_schema")
        if isinstance(wrapper, Mapping) and "schema" in wrapper:
            yield wrapper["schema"]
        schema = response_format.get("response_schema")
        if isinstance(schema, (list, tuple)):
            yield from schema
        elif schema is not None:
            yield schema


def request_size(tools: Any, response_format: Any, limit: int = CAP_BYTES) -> int:
    """The sum of :func:`expanded_size` over each schema of one request.

    Past *limit* the count stops, and the answer is ``limit + 1``.
    """
    total = 0
    for schema in _schemas(tools, response_format):
        total += expanded_size(schema, limit - total)
        if total > limit:
            return limit + 1
    return total


def budget_rule(tools: Any, response_format: Any) -> str | None:
    """:data:`RULE` when the schemas of one request pass :data:`CAP_BYTES`, else None."""
    return RULE if request_size(tools, response_format) > CAP_BYTES else None
