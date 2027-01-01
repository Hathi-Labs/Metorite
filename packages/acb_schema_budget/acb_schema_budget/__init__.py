"""The schema budget of the AI Router (task 4367).

Spec: ``project-docs/specs/customer_console.md`` §4.2.

**The package (task 4949).** This package imports the standard library only.
It imports litellm when :func:`install_litellm_bound` runs, so the caller
brings litellm. The Customer Console and ``acb_llm`` both depend on it, and
neither holds a copy. So the tenant side gets the bound with no import of
``customer_console`` (CP-2b, §6(d)).

**The fault.** litellm 1.103.0 copies the target of each ``$ref`` into a tool
schema before it sends the schema to Gemini, Vertex or Bedrock. On those paths
it sets no size limit. A chain of ``$defs`` where each entry holds two
``$ref`` to the next entry grows as 2^n. At n=30 a request of about 3 KB
grows until the memory runs out, on the serving loop of every tenant.

**The rule.** :func:`budget_rule` adds the expanded JSON size of each tool
schema and each response schema of one request. Above :data:`CAP_BYTES` it
returns :data:`RULE`. ``customer_console.main.chat_completions`` calls it ONCE, after the gates
and before any provider work, on a worker thread of the pool. It answers 400.
No other place counts: ``vertex_identity.signed_call`` runs on the event loop
for a stream.

**Two views.** Bedrock expands the schema as it came. Gemini first deletes
each ``strict`` key and each ``additionalProperties: false``
(:func:`_gemini_view`). A schema can fail on one path and expand on the
other, so the count reads both views and keeps the larger size.

**The fast count follows litellm's rules.** litellm pops the ``$defs`` of the
root and resolves a ``$ref`` by its last path segment. A ``$ref`` that is
already on the path of resolutions stays as written, so a cycle stops. An
unknown ``$ref`` stays as written. The count never expands the schema. A
definition that reaches no cycle keeps one size for all paths, so the 2^n
chain costs n steps. The path of resolutions is one shared set, so the memory
stays in proportion to the depth. Each step counts at least one byte, and the
count stops when the sum passes the cap, so the cap bounds the work.

**A live table.** A root ``definitions`` table stays in the tree, and litellm
writes resolved copies into it while it reads it. With no cycle in reach of
its entries, every ``$ref`` expands in full in any order, so the fast count
stays exact. Zod and Pydantic v1 schemas take this path. A table below the
root, or a root ``definitions`` entry that reaches a cycle, can grow with the
order of the walk. For those the count runs :func:`_unpack_like_litellm`, a
replica of litellm's ``unpack_defs``, on a copy. Its work budget is a quarter
of the cap, and it charges exact JSON bytes, so a number costs its digits. A
failure in the replica refuses the request (fail closed).

**The trade-off.** A large tool tree from OpenAPI that expands to about 1 MB
is now refused. So is a request to Anthropic between 1 MB and 10 MB, which
passes litellm's own 10 MB budget today. A schema with a live table whose
expansion copies more than 250 KB is refused too. Those changes are intended.
One cap for every vendor keeps the serving loop safe on each path.

**The hard bound (review of f7a2b122a9).** The count above is a PREDICTION,
made early so that a bomb costs no gate and no provider call. Three times a
rewrite between the count and litellm changed the schema, and the prediction
read low. So the count is not the guarantee. :func:`install_litellm_bound`
is. It puts a bound in place of each litellm 1.103.0 function in
:data:`_LITELLM_RESOLVERS`, at each binding. Each one runs with a work budget
or a count, and its result is measured. Past the cap it raises
:class:`SchemaTooLarge`, and no body is sent.

**The net (task 7075).** litellm maps the tools of a chat in
``get_optional_params``, for each vendor. The bound there checks the lists of
the schemas first, holds one sum for the whole request, and measures the
mapped result last. Task 7080 holds the scope.
 ``customer_console.main`` and ``acb_llm`` install
it when they load. ``tests/unit/test_schema_budget_tenant_bound.py`` checks
the gateway and ``acb_llm`` in a fresh process.
``tests/unit/test_router_schema_budget.py::TestTheOutboundBodyIsBounded``
runs the real Gemini, Vertex and Bedrock transforms on bombs and random graphs.

**The prediction is never low against plain litellm.** The count is never
below the length of ``json.dumps`` of the schema after the real
``unpack_defs``. The oracle test checks this on generated graphs.
"""
from __future__ import annotations

import contextlib
import copy
import json
from collections.abc import Callable, Iterator, Mapping
from contextvars import ContextVar
from typing import Any, NamedTuple

__all__ = [
    "CAP_BYTES",
    "RULE",
    "SchemaTooLarge",
    "budget_rule",
    "expanded_size",
    "install_litellm_bound",
    "request_size",
]

#: The most expanded JSON bytes that one request may send in schemas: the
#: sum over each tool's ``parameters`` and each response schema.
#: A real tool schema is under 100 KB. litellm's own 10 MB default holds the
#: serving loop for seconds, so the cap sits ten times below it.
CAP_BYTES = 1_000_000

#: The work budget of the replica (:func:`_replica_size`), as a part of the
#: limit. A unit is one byte copied, one name on a path, or one entry of a
#: merged definitions map. 250,000 units hold a recursive tool schema of
#: normal size, and the copy stays near 25 ms and a few MB.
_REPLICA_SHARE = 4

#: The most objects and lists in the expanded schemas of one request.
_MOST_OBJECTS = 50_000

#: The most entries of one ``anyOf``, ``oneOf``, ``allOf`` or list of types. No
#: real schema is near it: a long choice of values is an ``enum``.
_MOST_BRANCHES = 2_000

#: The text of the refusal. OUR words, and no part of the request.
RULE = (
    "the tool and response schemas are too large when each $ref is "
    f"resolved: the limit is {CAP_BYTES:,} bytes of JSON and {_MOST_OBJECTS:,} "
    "objects and lists for one request, and "
    f"{_MOST_BRANCHES:,} entries for one list of choices"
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
    """``len(json.dumps(value))``. Text, an int, a bool and null skip the encoder."""
    if isinstance(value, str):
        return _text_size(value)
    if value is True or value is None:
        return 4
    if value is False:
        return 5
    if type(value) is int:
        return len(str(value))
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


class _By(NamedTuple):
    """What a count adds for an object or a list, and for any other value."""

    frame: Callable[[Any], int]
    scalar: Callable[[Any], int]


def _objects_of(node: Any) -> int:
    """How many objects one object or list becomes for a vendor.

    litellm writes a list of types as one object for each type. A type that can also
    be null stays one object here: that is the usual form of an optional field.
    """
    kinds = node.get("type") if isinstance(node, Mapping) else None
    if not isinstance(kinds, (list, tuple)) or len(kinds) < 2:
        return 1
    return 1 if len(kinds) == 2 and "null" in kinds else 1 + len(kinds)


_BYTES = _By(_frame_size, _scalar_size)
_OBJECTS = _By(_objects_of, lambda _: 0)


def _children(node: Any) -> Iterator[Any]:
    if isinstance(node, Mapping):
        return iter(node.values())
    return iter(node)


def _json_size(node: Any, limit: int, by: _By = _BYTES) -> int:
    """``len(json.dumps(node))``, with no stack limit. Raises :class:`_Over`."""
    total = 0
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, (Mapping, list, tuple)):
            total += by.frame(item if isinstance(item, Mapping) else list(item))
            stack.extend(_children(item))
        else:
            total += by.scalar(item)
        if total > limit:
            raise _Over
    return total


# ── The fast count: definitions tables at the root only ──────────────────────


_PLAIN = "plain"
_INNER_TABLE = "inner table"
_CYCLE = "cycle"


def _shape(schema: Mapping[str, Any]) -> str:
    """:data:`_PLAIN`, :data:`_INNER_TABLE` or :data:`_CYCLE`.

    An inner table is a ``$defs`` or ``definitions`` key in any object other
    than the root. The two tables of the root are not inner. A root table that
    is not an object counts as inner, so that the replica meets it. A cycle of
    Python objects cannot come from JSON, and ``json.dumps`` cannot send it,
    so the count refuses it.
    """
    inner = any(
        schema.get(k) is not None and not isinstance(schema.get(k), Mapping) for k in _DEF_KEYS
    )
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
        if isinstance(node, Mapping) and node is not schema:
            inner = inner or any(k in node for k in _DEF_KEYS)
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


#: The most definitions that are only a ``$ref`` to the next one, in one count.
_MOST_HOPS = 20_000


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

    def __init__(self, defs: Mapping[str, Any], limit: int, by: _By = _BYTES) -> None:
        self.by = by
        self.defs = defs
        self.limit = limit
        #: Bytes counted so far. The walk credits each byte once, when it
        #: makes it, so this is the size of the expansion up to now.
        self.spent = 0
        self.memo: dict[Any, int] = {}
        self.cyclic_memo = 0
        self.hops = 0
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
            self.literal[ident] = _json_size(node, self.limit, self.by)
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
            if isinstance(node, Mapping) and "$ref" in node:
                self.hops += 1
                if self.hops > _MOST_HOPS:
                    raise _Over
        if isinstance(node, (Mapping, list, tuple)):
            items = node if isinstance(node, Mapping) else list(node)
            self._credit(self.by.frame(items))
            stack.append(("node", _children(items)))
            return
        self._credit(self.by.scalar(node))


#: The end of a children iterator.
_END: Any = object()


# ── The count of one schema, and of one request ──────────────────────────────


def _assign(parent: Any, key: Any, value: Any) -> None:
    """litellm's assignment: a dict takes a text key, a list an int index."""
    if isinstance(parent, dict) and isinstance(key, str):
        parent[key] = value
    if isinstance(parent, list) and isinstance(key, int):
        parent[key] = value


def _unpack_like_litellm(schema: dict[str, Any], defs: Any, budget: int) -> None:
    """``unpack_defs`` of litellm 1.103.0, step for step, with a work budget.

    The same queue, the same merge of the definitions tables, the same copy
    and the same path rule. So the replica grows a live table as litellm does,
    and fails where litellm fails, but for an inner table that is null or empty. Each step charges its work, and the
    replica raises :class:`_Over` when the work passes *budget*. The charge
    uses the exact JSON size, so a number costs its digits only.
    """
    from collections import deque

    spent = 0

    def charge(units: int) -> None:
        nonlocal spent
        spent += units
        if spent > budget:
            raise _Over

    def merged(active: dict[str, Any], node: Any) -> dict[str, Any]:
        tables = (node.get("$defs", {}), node.get("definitions", {}))
        if not any(tables):
            return active
        charge(len(active))
        return {**active, **tables[0], **tables[1]}

    root_defs = {**defs, **schema.get("$defs", {}), **schema.get("definitions", {})}
    queue: deque[tuple[Any, Any, Any, dict[str, Any], frozenset[str]]] = deque(
        [(schema, None, None, root_defs, frozenset())]
    )
    while queue:
        node, parent, key, active, chain = queue.popleft()
        charge(1)
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                if name in chain:
                    continue
                target = active.get(name)
                if target is None:
                    continue
                charge(_json_size(target, budget - spent) + len(chain))
                child_defs = merged(active, target)
                resolved = copy.deepcopy(target)
                if parent is not None and key is not None:
                    _assign(parent, key, resolved)
                else:
                    schema.clear()
                    schema.update(resolved)
                    resolved = schema
                queue.append((resolved, parent, key, child_defs, chain | {name}))
                continue
            current = merged(active, node)
            queue.extend((v, node, k, current, chain) for k, v in node.items())
        elif isinstance(node, list):
            queue.extend((item, node, i, active, chain) for i, item in enumerate(node))


def _replica_size(schema: Mapping[str, Any], limit: int, by: _By = _BYTES) -> int:
    """The size after :func:`_unpack_like_litellm`, on a copy.

    🔴 **It fails CLOSED.** litellm fails on some schemas in this view and not
    in another. For example, Gemini deletes each ``strict`` key first, and
    the expansion then runs (review P0). So any failure here refuses, and only
    the budget stops it otherwise.
    """
    work = copy.deepcopy(dict(schema))
    try:
        defs = work.pop("$defs", {})
        # The work is in bytes, also when the count is not.
        _unpack_like_litellm(
            work, defs, (limit if by is _BYTES else CAP_BYTES) // _REPLICA_SHARE)
    except _Over:
        raise
    except Exception:
        raise _Over from None
    return _json_size(work, limit, by)


def _gemini_view(schema: Mapping[str, Any]) -> Any:
    """*schema* after the passes that litellm's Gemini path runs first, or None.

    ``_map_function`` calls ``_remove_additional_properties`` and then
    ``_remove_strict_from_schema`` (litellm ``utils.py``). The first deletes
    each ``additionalProperties`` that is ``False``. The second deletes each
    key named ``strict``, a property name too. Bedrock runs neither pass. So
    the count reads both views. None means that the passes change nothing.
    """
    def gone(node: Mapping[Any, Any], key: Any) -> bool:
        return key == "strict" or (key == "additionalProperties" and node[key] is False)

    changed = False
    box: list[Any] = [None]
    # Each entry: a source node, the new container, and the key it goes to.
    stack: list[tuple[Any, Any, Any]] = [(schema, box, 0)]
    while stack:
        node, holder, key = stack.pop()
        if isinstance(node, Mapping):
            new: Any = {}
            for k in node:
                if gone(node, k):
                    changed = True
                    continue
                new[k] = None
                stack.append((node[k], new, k))
        elif isinstance(node, (list, tuple)):
            new = [None] * len(node)
            stack.extend((item, new, i) for i, item in enumerate(node))
        else:
            new = node
        holder[key] = new
    return box[0] if changed else None


def _schemas_only(table: Any) -> dict[str, Any]:
    """The entries of a table that are a schema: an object or a bool."""
    if not isinstance(table, Mapping):
        return {}
    return {k: v for k, v in table.items() if isinstance(v, (Mapping, bool))}


def _view_size(view: Any, limit: int, rebuilt: bool = False, by: _By = _BYTES) -> int:
    """The size of one view of a schema. Raises :class:`_Over`."""
    if not isinstance(view, Mapping):
        return _json_size(view, limit, by)
    shape = _shape(view)
    if shape == _CYCLE:
        raise _Over
    if shape == _INNER_TABLE:
        return _replica_size(view, limit, by)
    defs = view.get("$defs") or {}
    live = view.get("definitions") or {}
    if rebuilt:
        # The Vertex view keeps only what `vertex_identity._tool` keeps: an
        # object or a bool. A `null` that shadows a name is gone after the
        # rebuild, so it must not hide the target there. The raw view keeps it,
        # because litellm leaves such a `$ref` literal (review of 406d719de1).
        defs, live = _schemas_only(defs), _schemas_only(live)
    count = _FastCount({**defs, **live}, limit, by)
    # A root `definitions` table stays in the tree, and litellm writes into it
    # while it reads it. With no cycle in reach every $ref expands in full in
    # any order, so the fast count is exact. Else the replica runs.
    if any(name in count.cyclic for name in live):
        return _replica_size(view, limit, by)
    return count.size({k: v for k, v in view.items() if k != "$defs"})


def _size(schema: Any, limit: int, by: _By = _BYTES) -> int:
    if isinstance(schema, Mapping) and _shape(schema) == _CYCLE:
        raise _Over
    sizes = [_view_size(schema, limit, by=by)]
    stripped = _gemini_view(schema) if isinstance(schema, Mapping) else None
    if stripped is not None:
        sizes.append(_view_size(stripped, limit, by=by))
    if isinstance(schema, Mapping) and _has_non_schema_entry(schema):
        sizes.append(_view_size(schema, limit, rebuilt=True, by=by))
        if stripped is not None:
            sizes.append(_view_size(stripped, limit, rebuilt=True, by=by))
    return max(sizes)


def _has_non_schema_entry(schema: Mapping[str, Any]) -> bool:
    """True when a root table holds an entry that the Vertex rebuild drops."""
    for key in ("$defs", "definitions"):
        table = schema.get(key)
        if isinstance(table, Mapping) and len(_schemas_only(table)) != len(table):
            return True
    return False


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


def _too_many_objects(tools: Any, response_format: Any) -> bool:
    """True when the expanded schemas hold more than :data:`_MOST_OBJECTS` objects.

    It runs after :func:`request_size`, which bounds the same walk."""
    left = _MOST_OBJECTS
    try:
        for schema in _schemas(tools, response_format):
            left -= _size(schema, left, _OBJECTS)
    except _Over:
        return True
    return False


def _objects(value: Any) -> Iterator[Mapping[str, Any]]:
    """Each object inside *value*, one time. A value that holds itself ends too."""
    seen: set[int] = set()
    stack = [value]
    while stack:
        node = stack.pop()
        if not isinstance(node, (Mapping, list, tuple)) or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, Mapping):
            yield node
            stack.extend(node.values())
        else:
            stack.extend(node)


def _too_many_branches(value: Any) -> bool:
    """True when one list of *value* has more than :data:`_MOST_BRANCHES` entries."""
    return any(
        isinstance(entries, (list, tuple)) and len(entries) > _MOST_BRANCHES
        for node in _objects(value)
        for entries in map(node.get, ("anyOf", "oneOf", "allOf", "type"))
    )


def budget_rule(tools: Any, response_format: Any) -> str | None:
    """:data:`RULE` when the schemas of one request pass :data:`CAP_BYTES` or
    :data:`_MOST_OBJECTS`, else None."""
    if _too_many_branches((tools, response_format)):
        return RULE
    size = request_size(tools, response_format)
    # Each object has 2 bytes at least, so a smaller request needs no second count.
    if size > CAP_BYTES or (
            size > 2 * _MOST_OBJECTS and _too_many_objects(tools, response_format)):
        return RULE
    return None


# ── The hard bound of each litellm step ──────────────────────────────────────


#: The work budget of one expansion (see :func:`_unpack_like_litellm`). The
#: work is above the size of the result, because it counts each step too.
#: Twice the cap keeps a schema below the cap from a false refusal, and the
#: exact measure below holds the real cap.
_LITELLM_INLINE_BUDGET = 2 * CAP_BYTES

class SchemaTooLarge(ValueError):
    """An expansion past the cap. litellm raises ``ValueError`` for its own
    budget, so this is a ``ValueError`` too. The text is :data:`RULE`."""

    status_code = 400
    #: Read by ``router.find_schema_too_large``: the walk ends as a 400.
    schema_too_large = True

    def __init__(self) -> None:
        super().__init__(RULE)


#: What the schemas of one request came to so far, for each step.
_request: ContextVar[dict[str, int] | None] = ContextVar("schema_budget_request", default=None)

#: The most for all schemas of one request together, in one step. Twice the cap,
#: because litellm can map one tool two times.
_REQUEST_BYTES = 2 * CAP_BYTES


@contextlib.contextmanager
def _one_request() -> Iterator[None]:
    """One sum for each schema that litellm maps inside this block."""
    if _request.get() is not None:
        yield
        return
    token = _request.set({})
    try:
        yield
    finally:
        _request.reset(token)


def _measure(step: str, schema: Any) -> None:
    """Raise when *schema* passes the cap, or with the others of this request twice it."""
    sums = _request.get()
    spent = sums.get(step, 0) if sums is not None else 0
    try:
        size = _json_size(schema, min(CAP_BYTES, _REQUEST_BYTES - spent))
        # Twice as many as in :func:`budget_rule`, for the same reason as the bytes.
        made = sums.get(f"{step} objects", 0) if sums is not None else 0
        made += _json_size(schema, 2 * _MOST_OBJECTS - made, _OBJECTS)
    except _Over:
        raise SchemaTooLarge from None
    if sums is not None:
        sums[step] = spent + size
        sums[f"{step} objects"] = made


def _bounded_unpack_defs(
    schema: dict[str, Any], defs: dict[str, Any], max_inlined_bytes: int | None = None
) -> None:
    """The work of litellm's ``unpack_defs``, with a budget, then measured.

    ⚠️ It never calls litellm's own function (task 7075).
    :func:`_unpack_like_litellm` gives the same output with bounded work.

    The caller's budget holds when it is smaller. After the expansion the
    schema is measured exactly, and a schema past :data:`CAP_BYTES` raises.
    """
    budget = _LITELLM_INLINE_BUDGET
    if max_inlined_bytes is not None:
        budget = min(budget, max_inlined_bytes)
    try:
        _unpack_like_litellm(schema, defs, budget)
    except _Over:
        raise SchemaTooLarge from None
    _measure("unpack", schema)


#: The keys that ``_convert_schema_types`` moves.
_TYPE_FIELDS = ("properties", "required", "additionalProperties", "items",
                "minItems", "maxItems", "minProperties", "maxProperties")


def _objects_written(node: Mapping[str, Any], times: int, copied: int, listed: bool) -> int:
    """The objects of *node* in the result, without the schemas that the walk visits.

    *times* is the number of copies of the node, and *copied* that of its
    :data:`_TYPE_FIELDS`. Each value counts one time, here or at its own visit, with
    the weight of :func:`_objects_of`.
    """
    made = times * _objects_of(node)
    for key, value in node.items():
        if key == "type" or not isinstance(value, (dict, list)):
            continue
        if key == "items" and isinstance(value, dict):
            continue
        if key == "anyOf" and listed:
            continue  # litellm writes the types in its place.
        visited = isinstance(value, dict) if key == "properties" else (
            key == "anyOf" and isinstance(value, list))
        size = 1 if visited else _json_size(value, 2 * _MOST_OBJECTS, _OBJECTS)
        made += (copied if key in _TYPE_FIELDS else times) * size
    return made


def _convert_work(schema: Any, limit: int, sums: dict[str, int] | None = None) -> None:
    """Raise :class:`_Over` when ``_convert_schema_types`` would copy past *limit*,
    or write more than twice :data:`_MOST_OBJECTS` objects.

    It follows litellm's walk and copies nothing. Each step costs at least one, so
    the limit bounds the work here too. The result is measured later. *sums* holds
    what the other schemas of the request came to. Together they have twice the limit.
    """
    sums = {} if sums is None else sums
    spent, before = 0, sums.get("convert", 0)
    limit = min(limit, 2 * limit - before)
    made = sums.get("convert objects", 0)
    # Each entry: a node, and how many copies of it litellm holds at that point.
    stack: list[tuple[Any, int]] = [(schema, 1)]
    while stack:
        node, times = stack.pop()
        spent += times
        if spent > limit:
            raise _Over
        if not isinstance(node, dict):
            continue
        kinds = node.get("type")
        copies = 0
        listed = isinstance(kinds, list) and len(kinds) > 1
        if listed:
            spent += times * len(kinds)
            copies = sum(isinstance(k, str) and k in ("object", "array") for k in kinds)
        if copies:
            times *= copies
            for field in _TYPE_FIELDS:
                if field in node:
                    size = _json_size(node[field], limit)
                    # One copy only replaces the field, as for ["object", "null"].
                    # It costs work and no size, so a correct schema still passes.
                    spent += times * size if times > 1 else size // 8
        made += _objects_written(node, times // (copies or 1), times, listed)
        if spent > limit or made > 2 * _MOST_OBJECTS:
            raise _Over
        properties, items = node.get("properties"), node.get("items")
        if isinstance(properties, dict):
            stack.extend((child, times) for child in properties.values())
        stack.append((items, times))
        if not listed and isinstance(node.get("anyOf"), list):
            stack.extend((child, times) for child in node["anyOf"])
    sums["convert"], sums["convert objects"] = before + spent, made


def _bounded_convert_schema_types(schema: Any, depth: int = 0) -> None:
    """litellm's ``_convert_schema_types``, only when its copies stay small.

    litellm calls itself by this name with a larger *depth*.
    """
    if depth == 0:
        try:
            _convert_work(schema, CAP_BYTES, _request.get())
        except _Over:
            raise SchemaTooLarge from None
    _bounded_convert_schema_types.original(schema, depth)  # type: ignore[attr-defined]


def _bounded_build_vertex_schema(parameters: Any, add_property_ordering: bool = False) -> Any:
    """litellm's ``_build_vertex_schema``, with its result measured."""
    built = _bounded_build_vertex_schema.original(  # type: ignore[attr-defined]
        parameters, add_property_ordering)
    _measure("vertex", built)
    return built


#: The most entries that the OpenAI path may merge for one tool.
_MOST_MERGED = 250_000


def _merge_work(root: Mapping[str, Any]) -> None:
    """Raise :class:`_Over` when ``flatten_top_level_schema_combinators`` would merge
    more than :data:`_MOST_MERGED` entries. It follows litellm's walk and merges nothing."""
    # A merged branch cannot hold more than all the names of the schema.
    names = sum(map(_own_entries, _objects(root)))
    seen: dict[str, int] = {}
    spent = 0

    def branch(node: Any, depth: int, path: frozenset[str]) -> int:
        nonlocal spent
        spent += 1  # The walk itself costs too.
        if spent > _MOST_MERGED:
            raise _Over
        if not isinstance(node, Mapping) or depth > 32:  # litellm's own depth
            return 0
        ref = node.get("$ref")
        if isinstance(ref, str) and depth:
            if ref in seen or ref in path:
                return seen.get(ref, 0)
            table, _, name = ref.removeprefix("#/").partition("/")
            held = root.get(table) if ref in (f"#/$defs/{name}", f"#/definitions/{name}") else None
            target = held.get(name) if isinstance(held, Mapping) else None
            seen[ref] = branch(target, depth + 1, path | {ref})
            return seen[ref]
        entries = _own_entries(node)
        for key in ("allOf", "anyOf", "oneOf"):
            if isinstance(node.get(key), list):
                entries += sum(branch(child, depth + 1, path) for child in node[key])
        spent += len(node) + entries
        if spent > _MOST_MERGED:
            raise _Over
        return min(entries, names)

    branch(root, 0, frozenset())


def _own_entries(node: Mapping[str, Any]) -> int:
    held = (node.get("properties"), node.get("required"))
    return sum(len(value) for value in held if isinstance(value, (Mapping, list)))


def _bounded_flatten(schema: Any) -> Any:
    """litellm's ``flatten_top_level_schema_combinators``, only when it merges little."""
    if isinstance(schema, Mapping):
        try:
            _merge_work(schema)
        except _Over:
            raise SchemaTooLarge from None
    return _bounded_flatten.original(schema)  # type: ignore[attr-defined]


def _bounded_bedrock_tools(tools: Any, model: str | None = None) -> Any:
    """litellm's ``_bedrock_tools_pt``, with one sum for all the tools."""
    with _one_request():
        return _bounded_bedrock_tools.original(tools, model=model)  # type: ignore[attr-defined]


#: The mapped values of ``get_optional_params`` that hold a schema.
_MAPPED = ("tools", "functions", "response_format", "response_schema",
           "response_json_schema", "output_format", "output_config", "outputConfig", "format")


#: The arguments of ``get_optional_params`` that hold a schema of the caller.
_GIVEN = ("tools", "functions", "response_format")


def _own_copy(value: Any) -> Any:
    """A copy of *value*. A value that does not copy comes back as it is."""
    if not isinstance(value, (dict, list)):
        return value
    try:
        return copy.deepcopy(value)
    except Exception:
        return value


def _bounded_get_optional_params(*args: Any, **kwargs: Any) -> Any:
    """litellm's ``get_optional_params``: the net for each vendor.

    litellm changes the schemas in place while it maps them. Each call works on its
    own copy, so a second try starts from what the caller sent (task 7144).
    """
    if _too_many_branches([kwargs.get(k) for k in _GIVEN]):
        raise SchemaTooLarge
    kwargs.update({k: _own_copy(kwargs[k]) for k in _GIVEN if k in kwargs})
    with _one_request():
        mapped = _bounded_get_optional_params.original(*args, **kwargs)  # type: ignore[attr-defined]
    if isinstance(mapped, dict):
        try:
            _json_size([mapped[key] for key in _MAPPED if key in mapped], _REQUEST_BYTES)
        except _Over:
            raise SchemaTooLarge from None
    return mapped


def _bounded_resolve_oci_schema_refs(schema: Any) -> Any:
    """litellm's ``resolve_oci_schema_refs``, with a budget DURING the work.

    OCI has its own resolver, and it takes no budget. This copy gives the
    same output (``test_the_oci_copy_matches_litellm`` checks it on the oracle
    graphs). Each node it builds adds a lower bound of its JSON bytes, and a
    total past :data:`_LITELLM_INLINE_BUDGET` raises at once. The result is
    then measured exactly against :data:`CAP_BYTES`.
    """
    raw_defs = schema.get("$defs") if isinstance(schema, dict) else None
    defs: dict[str, Any] = raw_defs if isinstance(raw_defs, dict) else {}
    resolving_stack: set[str] = set()
    spent = 0

    def _charge(cost: int) -> None:
        nonlocal spent
        spent += cost
        if spent > _LITELLM_INLINE_BUDGET:
            raise SchemaTooLarge

    def _resolve(obj: Any) -> Any:
        if isinstance(obj, dict):
            ref = obj.get("$ref")
            if ref is not None:
                if isinstance(ref, str) and ref.startswith("#/$defs/"):
                    _charge(1)
                    key = ref.split("/")[-1]
                    if key in resolving_stack:
                        return {"type": "object"}
                    resolving_stack.add(key)
                    try:
                        return _resolve(defs.get(key, obj))
                    finally:
                        resolving_stack.discard(key)
                _charge(2)
                return obj
            # `{}` and, for each entry, at least `"":` and a separator.
            _charge(2 + 4 * len(obj))
            return {k: _resolve(v) for k, v in obj.items()}
        if isinstance(obj, list):
            _charge(2 + len(obj))
            return [_resolve(item) for item in obj]
        _charge(1)
        return obj

    resolved = _resolve(schema)
    if isinstance(resolved, dict):
        resolved.pop("$defs", None)
    _measure("oci", resolved)
    return resolved


#: Each litellm 1.103.0 function that has a bound, the bound
#: that replaces it, and the modules that hold a name for it. A module that
#: imports the name at call time reads it from the first module, so one entry
#: covers it. ``factory._bedrock_tools_pt``, the Anthropic transform and
#: ``unpack_legacy_defs`` read ``unpack_defs`` from ``common_utils``.
#: ``TestTheOutboundBodyIsBounded`` fails if litellm adds a new binding.
_LITELLM_RESOLVERS: tuple[tuple[str, Any, tuple[str, ...]], ...] = (
    (
        "unpack_defs",
        _bounded_unpack_defs,
        (
            "litellm.litellm_core_utils.prompt_templates.common_utils",
            "litellm.llms.vertex_ai.common_utils",
        ),
    ),
    (
        "_convert_schema_types",
        _bounded_convert_schema_types,
        ("litellm.llms.vertex_ai.common_utils",),
    ),
    (
        "_build_vertex_schema",
        _bounded_build_vertex_schema,
        (
            "litellm.llms.vertex_ai.common_utils",
            "litellm.llms.vertex_ai.gemini.vertex_and_google_ai_studio_gemini",
            "litellm.llms.gemini.google_genai.transformation",
        ),
    ),
    (
        "flatten_top_level_schema_combinators",
        _bounded_flatten,
        ("litellm.litellm_core_utils.prompt_templates.common_utils",),
    ),
    (
        "_bedrock_tools_pt",
        _bounded_bedrock_tools,
        (
            "litellm.litellm_core_utils.prompt_templates.factory",
            "litellm.llms.bedrock.chat.converse_transformation",
        ),
    ),
    (
        "get_optional_params",
        _bounded_get_optional_params,
        ("litellm.utils", "litellm.main", "litellm.batch_completion.main"),
    ),
    (
        "resolve_oci_schema_refs",
        _bounded_resolve_oci_schema_refs,
        (
            "litellm.llms.oci.common_utils",
            "litellm.llms.oci.chat.generic",
            "litellm.llms.oci.chat.cohere",
        ),
    ),
)


def install_litellm_bound() -> None:
    """Put each bound at each of its bindings. Safe to call again."""
    import importlib

    for name, bound, module_names in _LITELLM_RESOLVERS:
        modules = [importlib.import_module(m) for m in module_names]
        original = getattr(bound, "original", None)
        if original is None:
            original = getattr(modules[0], name)
            bound.original = original
        for module in modules:
            held = getattr(module, name)
            if held is not bound:
                if held is not original:
                    raise RuntimeError(f"{module.__name__}.{name} is not litellm's own")
                setattr(module, name, bound)
