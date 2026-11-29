"""The env check of each process spawn in an agent's ``agents.py`` (task 691).

Before WS-49 BH-1 the wrapper template of ``loader._sync_new_skills`` gave the
script the whole gateway env. A clone keeps such a wrapper until it changes,
and a person may have edited it. So this module reads the code through
``ast`` and finds each call that starts a process. It never looks for the
names that the template used.

A spawn is safe when its ``env=`` comes from ``acb_common.child_env``, or is
a literal that names no form of ``os.environ``. A spawn with no ``env=``,
with ``env=None`` or with a form of ``os.environ`` (an alias, a copy, an
unpack, a name bound from it) gets the whole env. This module upgrades such a
spawn to ``child_env`` when it can. Otherwise it refuses the function that
holds it. A function with no spawn is never changed.

The receiver of a call decides if the call is a spawn: ``subprocess``, ``os``,
``pty`` and ``asyncio`` under any alias, and the names imported from them. A
method of any other object (``client.run``, ``_a.run``) is never a spawn.
``asyncio.to_thread`` and ``functools.partial`` count only when their first
argument is a spawn.

This module holds no I/O. ``loader`` runs it at the import, in memory. Nothing
writes the clone (owner decision, 2026-11-29).
Fence: ``tests/unit/test_old_wrapper_upgrade.py``.
"""
from __future__ import annotations

import ast
import itertools
import re
from dataclasses import dataclass, field

#: What a refused tool says when the model calls it.
WRAPPER_REFUSED_TEXT = (
    "This tool is off. Its wrapper in agents.py passes the whole server "
    "environment to the script, and Metorite could not upgrade it. Edit the "
    "wrapper to use child_env (WS-49 BH-1)."
)
CHILD_ENV_IMPORT = "from acb_common.child_env import child_env as _child_env"
#: The name of a module-level spawn in the lists that come back.
MODULE_UNIT = "<module>"

#: The docstring that every version of the template writes. It names the skill.
_WRAPPER_DOC = re.compile(r"\ARun (?P<stem>.+) \((?P<skill>.+)\)\. Pass CLI args as strings\.\Z")
#: The line breaks of the Python tokenizer. ``ast`` counts lines by these.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_UNKNOWN = "?"

#: The modules that a name can stand for. Any other dotted name is a function.
_KNOWN_MODULES = frozenset({
    "os", "os.path", "subprocess", "asyncio", "asyncio.subprocess", "functools",
    "sys", "importlib", "pty", "copy", "acb_common", "acb_common.child_env",
})
#: A spawn that takes ``env=``. The upgrade adds it.
_ENV_SPAWNS = frozenset({
    "subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call",
    "subprocess.check_output", "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell", "asyncio.subprocess.create_subprocess_exec",
    "asyncio.subprocess.create_subprocess_shell",
})
#: A spawn that takes no ``env=`` keyword. It is refused, never rewritten.
_NO_ENV_SPAWNS = frozenset({
    "os.system", "os.popen", "os.startfile", "os.posix_spawn", "os.posix_spawnp",
    "subprocess.getoutput", "subprocess.getstatusoutput", "pty.spawn",
    *(f"os.{name}" for name in (
        "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
        "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp",
        "spawnvpe",
    )),
})
_SPAWNS = _ENV_SPAWNS | _NO_ENV_SPAWNS
#: A call that passes its keywords on to its first argument.
_FORWARDERS = frozenset({"asyncio.to_thread", "functools.partial"})
_SEAM_FNS = frozenset({
    "acb_common.child_env.child_env", "acb_common.child_env.copilot_env",
    "acb_common.child_env.docker_env",
})
_ENVIRON = frozenset({"obj:os.environ", "obj:os.environb"})
#: A module that a function may only reach through an attribute. Passed as a
#: value, it can reach a spawn that this check cannot see.
_SPAWN_MODULES = frozenset({
    "mod:subprocess", "mod:asyncio", "mod:asyncio.subprocess", "mod:pty", "mod:os", "mod:sys",
})
#: A method of a dict that reads it and changes nothing.
_READ_METHODS = frozenset({
    "get", "keys", "values", "items", "copy", "__getitem__", "__contains__", "__len__",
    "__iter__", "__repr__",
})
#: A builtin that may take an env dict as an argument and changes nothing in it.
_READ_BUILTINS = frozenset({
    f"builtin:{name}" for name in (
        "dict", "len", "sorted", "list", "repr", "str", "bool", "print", "isinstance", "iter",
        "set", "tuple",
    )
})
#: A module constant that holds no env value.
_SAFE_CONSTANTS = frozenset({
    "fn:os.sep", "fn:os.pathsep", "fn:os.linesep", "fn:os.curdir", "fn:os.pardir",
    "fn:os.devnull", "fn:sys.executable", "fn:sys.prefix", "fn:sys.base_prefix",
    "fn:sys.platform",
})
#: A method of an event loop that starts a process. The receiver is a loop
#: object that the resolver cannot follow, so the name alone decides.
_LOOP_SPAWNS = frozenset({"subprocess_exec", "subprocess_shell"})
_COPIES = frozenset({"copy.copy", "copy.deepcopy"})
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
_DEPTH = 16


def _norm(name: str) -> str:
    head, _, rest = name.partition(".")
    if head in ("posix", "nt"):
        head = "os"
    return f"{head}.{rest}" if rest else head


def _symbol(full: str) -> str:
    full = _norm(full)
    if full in _KNOWN_MODULES:
        return "mod:" + full
    if "obj:" + full in _ENVIRON:
        return "obj:" + full
    return "fn:" + full


def _is_str(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is str


def _parse(text: str) -> ast.Module | None:
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


class _Source:
    """Map an ``ast`` position (a line, and a column in UTF-8 bytes) to an
    index in the text."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.starts = [0, *(m.end() for m in _LINE_BREAK.finditer(text))]

    def line_start(self, lineno: int) -> int:
        return self.starts[lineno - 1]

    def line_end(self, lineno: int) -> int:
        """The index after the line break of *lineno*."""
        return self.starts[lineno] if lineno < len(self.starts) else len(self.text)

    def index(self, lineno: int, col: int) -> int:
        begin = self.line_start(lineno)
        line = self.text[begin: self.line_end(lineno)]
        return begin + len(line.encode("utf-8")[:col].decode("utf-8"))

    def start(self, node: ast.AST) -> int:
        return self.index(node.lineno, node.col_offset)  # type: ignore[attr-defined]

    def end(self, node: ast.AST) -> int:
        return self.index(node.end_lineno, node.end_col_offset)  # type: ignore[attr-defined]

    def segment(self, node: ast.AST) -> str:
        return self.text[self.start(node): self.end(node)]

    def newline(self, lineno: int) -> str:
        """The line break at the end of *lineno*, or LF on the last line."""
        found = _LINE_BREAK.search(self.text, self.line_start(lineno))
        return found.group(0) if found else "\n"


@dataclass(eq=False)
class _Binding:
    kind: str  # "import", "assign" or "other"
    scope: _Scope
    symbol: str = _UNKNOWN
    value: ast.expr | None = None
    node: ast.AST | None = None


@dataclass(eq=False)
class _Scope:
    node: ast.AST
    parent: _Scope | None
    unit: ast.AST | None  # the def that a stub can turn off, or None at module level
    key: tuple[str, ...]
    names: dict[str, list[_Binding]] = field(default_factory=dict)
    declared_global: set[str] = field(default_factory=set)
    declared_nonlocal: set[str] = field(default_factory=set)
    star_modules: list[str] = field(default_factory=list)


@dataclass
class _Env:
    kind: str  # "safe", "whole" or "unknown"
    extras: list[tuple[str, str]] = field(default_factory=list)
    binding: _Binding | None = None


@dataclass(eq=False)
class _Unit:
    key: tuple[str, ...]
    node: ast.AST | None
    edits: list[tuple[int, int, str]] = field(default_factory=list)
    refuse: str | None = None
    edited_bindings: set[int] = field(default_factory=set)

    @property
    def name(self) -> str:
        return ".".join(self.key) if self.key else MODULE_UNIT

    @property
    def skill(self) -> str:
        doc = ast.get_docstring(self.node, clean=False) if isinstance(self.node, _DEFS) else None
        match = _WRAPPER_DOC.match(doc or "")
        return match.group("skill") if match else "?"


def _own_nodes(root: ast.AST) -> list[ast.AST]:
    """Each node that runs in the scope of *root*, in the order of the text.

    The walk takes the decorators and defaults of a nested def or class, and
    never its body.
    """
    start: list[ast.AST] = [root.body] if isinstance(root, ast.Lambda) else list(root.body)  # type: ignore[attr-defined]
    out: list[ast.AST] = []
    stack = list(reversed(start))
    while stack:
        node = stack.pop()
        out.append(node)
        if isinstance(node, _SCOPE_NODES):
            outer: list[ast.AST] = list(getattr(node, "decorator_list", []))
            if isinstance(node, ast.ClassDef):
                outer += [*node.bases, *(k.value for k in node.keywords)]
            else:
                outer += [*node.args.defaults, *(d for d in node.args.kw_defaults if d)]
            stack.extend(reversed(outer))
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return out


def _all_args(args: ast.arguments) -> list[ast.arg]:
    out = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    out += [a for a in (args.vararg, args.kwarg) if a is not None]
    return out


class _Analysis:
    """The scopes, the bindings and the spawns of one parsed ``agents.py``."""

    def __init__(self, tree: ast.Module, src: _Source) -> None:
        self.tree = tree
        self.src = src
        self.parent: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                self.parent[child] = node
        self.module = _Scope(tree, None, None, ())
        self.scopes: list[_Scope] = [self.module]
        self.own: dict[int, list[ast.AST]] = {}
        # Each cache holds a fail-closed value while its entry is in work, so
        # a cycle (``a = b`` and ``b = a``) ends at once.
        self._resolved: dict[tuple[int, int], frozenset[str]] = {}
        self._envs: dict[tuple[int, int], _Env] = {}
        self._mentions: dict[tuple[int, int], bool] = {}
        self._uses: dict[tuple[str, int], bool] = {}
        self._build(self.module)

    # -- the scopes ------------------------------------------------------

    def _build(self, scope: _Scope) -> None:
        own = _own_nodes(scope.node)
        self.own[id(scope)] = own
        for node in own:
            if isinstance(node, ast.Global):
                scope.declared_global.update(node.names)
            elif isinstance(node, ast.Nonlocal):
                scope.declared_nonlocal.update(node.names)
        if isinstance(scope.node, (*_DEFS, ast.Lambda)):
            for arg in _all_args(scope.node.args):  # type: ignore[attr-defined]
                self._bind(scope, arg.arg, _Binding("other", scope))
        counters: dict[str, int] = {}
        assigned: set[int] = set()
        for node in own:
            if isinstance(node, _SCOPE_NODES):
                name = "<lambda>" if isinstance(node, ast.Lambda) else node.name
                if not isinstance(node, ast.Lambda):
                    self._bind(scope, name, _Binding("other", scope))
                seen = counters.get(name, 0)
                counters[name] = seen + 1
                unit = node if isinstance(node, _DEFS) else scope.unit
                part = name if not seen else f"{name}#{seen}"
                child = _Scope(node, scope, unit, (*scope.key, part))
                self.scopes.append(child)
                self._build(child)
            elif isinstance(node, ast.Import | ast.ImportFrom):
                self._bind_import(scope, node)
            elif isinstance(node, ast.Assign | ast.AnnAssign | ast.NamedExpr):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if node.value is not None and len(targets) == 1 and isinstance(targets[0], ast.Name):
                    self._bind(scope, targets[0].id,
                               _Binding("assign", scope, value=node.value, node=node))
                    assigned.add(id(targets[0]))
            elif (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store | ast.Del)
                    and id(node) not in assigned):
                self._bind(scope, node.id, _Binding("other", scope))
            elif isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar) and node.name:
                self._bind(scope, node.name, _Binding("other", scope))
            elif isinstance(node, ast.MatchMapping) and node.rest:
                self._bind(scope, node.rest, _Binding("other", scope))

    def _bind_import(self, scope: _Scope, node: ast.Import | ast.ImportFrom) -> None:
        for alias in node.names:
            if isinstance(node, ast.Import):
                name = alias.asname or alias.name.split(".")[0]
                module = alias.name if alias.asname else alias.name.split(".")[0]
                self._bind(scope, name, _Binding("import", scope, symbol="mod:" + _norm(module)))
            elif node.level or node.module is None:
                self._bind(scope, alias.asname or alias.name, _Binding("other", scope))
            elif alias.name == "*":
                scope.star_modules.append(_norm(node.module))
            else:
                symbol = _symbol(f"{node.module}.{alias.name}")
                self._bind(scope, alias.asname or alias.name, _Binding("import", scope, symbol=symbol))

    def _func_parent(self, scope: _Scope) -> _Scope:
        s = scope.parent
        while s is not None and isinstance(s.node, ast.ClassDef):
            s = s.parent
        return s or self.module

    def _bind(self, scope: _Scope, name: str, binding: _Binding) -> None:
        target = scope
        if name in scope.declared_global:
            target = self.module
        elif name in scope.declared_nonlocal:
            target = self._func_parent(scope)
        target.names.setdefault(name, []).append(binding)

    def lookup(self, name: str, scope: _Scope) -> list[_Binding] | None:
        if name in scope.declared_global:
            return self.module.names.get(name) or self._star(name)
        s: _Scope | None = self._func_parent(scope) if name in scope.declared_nonlocal else scope
        first = True
        while s is not None:
            if isinstance(s.node, ast.ClassDef) and not first:
                s = s.parent
                continue
            if name in s.names:
                return s.names[name]
            first = False
            s = s.parent
        return self._star(name)

    def _star(self, name: str) -> list[_Binding] | None:
        for module in self.module.star_modules:
            return [_Binding("import", self.module, symbol=_symbol(f"{module}.{name}"))]
        return None

    # -- what an expression stands for -------------------------------------

    def resolve(self, expr: ast.AST, scope: _Scope, depth: int = 0) -> frozenset[str]:
        key = (id(expr), id(scope))
        if key not in self._resolved:
            self._resolved[key] = frozenset({_UNKNOWN})
            self._resolved[key] = self._resolve(expr, scope, depth)
        return self._resolved[key]

    def _resolve(self, expr: ast.AST, scope: _Scope, depth: int) -> frozenset[str]:
        if depth > _DEPTH:
            return frozenset({_UNKNOWN})
        if isinstance(expr, ast.Name):
            bindings = self.lookup(expr.id, scope)
            if bindings is None:
                return frozenset({"builtin:" + expr.id})
            out: set[str] = set()
            for b in bindings:
                if b.kind == "import":
                    out.add(b.symbol)
                elif b.kind == "assign" and b.value is not None:
                    out |= self.resolve(b.value, b.scope, depth + 1)
                else:
                    out.add(_UNKNOWN)
            return frozenset(out)
        if isinstance(expr, ast.Attribute):
            return self._attr(self.resolve(expr.value, scope, depth + 1), expr.attr)
        if isinstance(expr, ast.Call):
            return self._call_symbol(expr, scope, depth)
        if isinstance(expr, ast.Subscript):
            base = self.resolve(expr.value, scope, depth + 1)
            if "fn:sys.modules" in base and _is_str(expr.slice):
                return frozenset({"mod:" + _norm(expr.slice.value)})  # type: ignore[attr-defined]
        return frozenset({_UNKNOWN})

    @staticmethod
    def _attr(base: frozenset[str], attr: str) -> frozenset[str]:
        return frozenset(
            _symbol(f"{s[4:]}.{attr}") if s.startswith("mod:") else _UNKNOWN for s in base
        )

    def _call_symbol(self, expr: ast.Call, scope: _Scope, depth: int) -> frozenset[str]:
        func = self.resolve(expr.func, scope, depth + 1)
        args = expr.args
        if "fn:functools.partial" in func and args:
            # ``partial(<spawn>, ...)`` is a spawn too, and so is each call of it.
            inner = _spawn_names(self.resolve(args[0], scope, depth + 1))
            if inner:
                return frozenset("partial:" + name for name in inner)
        if (isinstance(expr.func, ast.Attribute) and expr.func.attr == "get" and args
                and _is_str(args[0])
                and "fn:sys.modules" in self.resolve(expr.func.value, scope, depth + 1)):
            return frozenset({"mod:" + _norm(args[0].value)})  # type: ignore[attr-defined]
        if args and _is_str(args[0]):
            name = args[0].value  # type: ignore[attr-defined]
            if "builtin:__import__" in func:
                return frozenset({"mod:" + _norm(name.split(".")[0])})
            if "fn:importlib.import_module" in func:
                return frozenset({"mod:" + _norm(name)})
        if "builtin:getattr" in func and len(args) >= 2 and _is_str(args[1]):
            base = self.resolve(args[0], scope, depth + 1)
            return self._attr(base, args[1].value)  # type: ignore[attr-defined]
        return frozenset({_UNKNOWN})

    def fns(self, expr: ast.AST, scope: _Scope) -> set[str]:
        return {s[3:] for s in self.resolve(expr, scope) if s.startswith("fn:")}

    def spawns(self, expr: ast.AST, scope: _Scope) -> set[str]:
        """The spawn that *expr* stands for: a spawn function, or a partial of one."""
        return _spawn_names(self.resolve(expr, scope))

    # -- the env of a spawn -------------------------------------------------

    def is_environ(self, expr: ast.AST, scope: _Scope, depth: int = 0) -> bool:
        """True when *expr* holds the whole env, by name or by value."""
        if (isinstance(expr, ast.Name | ast.Attribute | ast.Subscript | ast.Call)
                and self.resolve(expr, scope, depth) & _ENVIRON):
            return True
        if isinstance(expr, ast.Name):
            return self.env_class(expr, scope, depth + 1).kind == "whole"
        return False

    def mentions_whole(self, expr: ast.AST, scope: _Scope, depth: int = 0) -> bool:
        """True when *expr* uses the whole env. One read (``E["X"]``,
        ``E.get("X")``) is not a use."""
        key = (id(expr), id(scope))
        if key not in self._mentions:
            self._mentions[key] = True
            self._mentions[key] = self._mentions_whole(expr, scope, depth)
        return self._mentions[key]

    def _mentions_whole(self, expr: ast.AST, scope: _Scope, depth: int) -> bool:
        if depth > _DEPTH:
            return True
        for node in ast.walk(expr):
            if not self.is_environ(node, scope, depth + 1):
                continue
            parent = self.parent.get(node)
            if isinstance(parent, ast.Subscript) and parent.value is node:
                continue
            outer = self.parent.get(parent) if parent is not None else None
            if (isinstance(parent, ast.Attribute) and parent.value is node and parent.attr == "get"
                    and isinstance(outer, ast.Call) and outer.func is parent):
                continue
            return True
        return False

    def _seg(self, node: ast.AST) -> str:
        return self.src.segment(node)

    def env_class(self, expr: ast.AST, scope: _Scope, depth: int = 0) -> _Env:
        """What the env value *expr* gives a child."""
        key = (id(expr), id(scope))
        if key not in self._envs:
            self._envs[key] = _Env("unknown")
            self._envs[key] = self._env_class(expr, scope, depth)
        return self._envs[key]

    def _env_class(self, expr: ast.AST, scope: _Scope, depth: int) -> _Env:
        if depth > _DEPTH:
            return _Env("unknown")
        if isinstance(expr, ast.Constant) and expr.value is None:
            return _Env("whole")
        if not isinstance(expr, ast.Name) and self.resolve(expr, scope, depth) & _ENVIRON:
            return _Env("whole")
        if isinstance(expr, ast.Name):
            return self._name_env(expr, scope, depth)
        if isinstance(expr, ast.Call):
            return self._call_env(expr, scope, depth)
        if isinstance(expr, ast.Dict):
            return self._dict_env(expr, scope, depth)
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
            left = self.env_class(expr.left, scope, depth + 1)
            right = self.env_class(expr.right, scope, depth + 1)
            if "unknown" in (left.kind, right.kind):
                return _Env("unknown")
            if left.kind == right.kind == "safe":
                return _Env("safe")
            extras: list[tuple[str, str]] = []
            for side, env in ((expr.left, left), (expr.right, right)):
                if env.kind == "whole":
                    extras += env.extras
                elif isinstance(side, ast.Dict) and None not in side.keys:
                    extras += [(self._seg(k), self._seg(v))  # type: ignore[arg-type]
                               for k, v in zip(side.keys, side.values, strict=True)]
                else:
                    return _Env("unknown")  # a safe name: its pairs are out of reach
            return _Env("whole", extras)
        return _Env("unknown")

    def _name_env(self, expr: ast.Name, scope: _Scope, depth: int) -> _Env:
        bindings = self.lookup(expr.id, scope)
        if not bindings:
            return _Env("unknown")
        classes: list[_Env] = []
        for b in bindings:
            if b.kind == "import":
                classes.append(_Env("whole" if b.symbol in _ENVIRON else "unknown"))
            elif b.kind == "assign" and b.value is not None:
                classes.append(self.env_class(b.value, b.scope, depth + 1))
            else:
                classes.append(_Env("unknown"))
        if not self.uses_safe(expr.id, bindings, depth):
            return _Env("unknown")
        kinds = {c.kind for c in classes}
        if kinds == {"safe"}:
            return _Env("safe")
        if "unknown" in kinds or "safe" in kinds:
            return _Env("unknown")
        if len(bindings) == 1 and bindings[0].kind == "assign":
            return _Env("whole", classes[0].extras, bindings[0])
        return _Env("whole")

    # -- each use of an env name ---------------------------------------------

    def uses_safe(self, name: str, bindings: list[_Binding], depth: int) -> bool:
        """True when no use of the variable can put the whole env in it.

        The walk takes each load of the variable in each scope: a subscript
        store, a method call, an alias and an argument. Each one must carry a
        value that is proven safe. Any other use fails closed.
        """
        key = (name, id(bindings))
        if key not in self._uses:
            self._uses[key] = False  # a cycle fails closed
            self._uses[key] = depth <= _DEPTH and all(
                self._use_safe(node, scope, depth + 1) for node, scope in self._uses_of(name, bindings)
            )
        return self._uses[key]

    def _uses_of(self, name: str, bindings: list[_Binding]) -> list[tuple[ast.Name, _Scope]]:
        out: list[tuple[ast.Name, _Scope]] = []
        for scope in self.scopes:
            for node in self.own[id(scope)]:
                if (isinstance(node, ast.Name) and node.id == name
                        and isinstance(node.ctx, ast.Load) and self.lookup(name, scope) is bindings):
                    out.append((node, scope))
        return out

    def _use_safe(self, node: ast.Name, scope: _Scope, depth: int) -> bool:
        parent = self.parent.get(node)
        if isinstance(parent, ast.keyword):
            return parent.arg == "env"  # the spawn reads it
        if isinstance(parent, ast.Subscript) and parent.value is node:
            if isinstance(parent.ctx, ast.Load | ast.Del):
                return True
            return self._store_safe(parent, scope, depth)
        if isinstance(parent, ast.Attribute) and parent.value is node:
            call = self.parent.get(parent)
            if parent.attr in _READ_METHODS:
                return True
            if not (isinstance(call, ast.Call) and call.func is parent):
                return False  # ``u = e.update`` hides the mutation
            return self._mutator_safe(parent.attr, call, scope, depth)
        if isinstance(parent, ast.Assign | ast.AnnAssign) and parent.value is node:
            # A walrus is not here: ``(f := e).update(...)`` uses the value too.
            targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
            if (len(targets) != 1 or not isinstance(targets[0], ast.Name)
                    or isinstance(scope.node, ast.ClassDef)):
                return False
            alias = self.lookup(targets[0].id, scope)
            return alias is not None and self.uses_safe(targets[0].id, alias, depth)
        if isinstance(parent, ast.Call) and node in parent.args:
            callee = self.resolve(parent.func, scope)
            return bool(callee) and callee <= _READ_BUILTINS
        if isinstance(parent, ast.Dict):
            return any(k is None and v is node for k, v in zip(parent.keys, parent.values, strict=True))
        if isinstance(parent, ast.For | ast.comprehension):
            return parent.iter is node
        if isinstance(parent, ast.If | ast.While | ast.Assert):
            return parent.test is node
        if isinstance(parent, ast.BoolOp):
            outer = self.parent.get(parent)
            return isinstance(outer, ast.If | ast.While | ast.Assert) and outer.test is parent
        return isinstance(parent, ast.Compare | ast.Return | ast.Expr | ast.FormattedValue) or (
            isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not)
        )

    def _store_safe(self, target: ast.Subscript, scope: _Scope, depth: int) -> bool:
        """``e[k] = v``. A constant key takes one value, so a single read of
        the env is enough. Any other key needs a value that is proven safe."""
        stmt = self.parent.get(target)
        if isinstance(stmt, ast.Assign) and target in stmt.targets:
            value: ast.AST | None = stmt.value
        elif isinstance(stmt, ast.AugAssign | ast.AnnAssign) and stmt.target is target:
            value = stmt.value
        else:
            return False
        if value is None:
            return True
        if _is_str(target.slice):
            return not self.mentions_whole(value, scope, depth)
        return self.safe_value(value, scope, depth)

    def _mutator_safe(self, attr: str, call: ast.Call, scope: _Scope, depth: int) -> bool:
        if attr in ("pop", "popitem", "clear", "__delitem__"):
            return True
        if attr in ("update", "__ior__"):
            for arg in call.args:
                if isinstance(arg, ast.Dict):
                    if any(k is None or not _is_str(k) for k in arg.keys) or any(
                        self.mentions_whole(v, scope, depth) for v in arg.values
                    ):
                        return False
                elif self.env_class(arg, scope, depth).kind != "safe":
                    return False
            for kw in call.keywords:
                if kw.arg is None:
                    if self.env_class(kw.value, scope, depth).kind != "safe":
                        return False
                elif self.mentions_whole(kw.value, scope, depth):
                    return False
            return True
        if attr in ("setdefault", "__setitem__"):
            if call.keywords or not call.args:
                return False
            if len(call.args) < 2:
                return True
            if _is_str(call.args[0]):
                return not self.mentions_whole(call.args[1], scope, depth)
            return self.safe_value(call.args[1], scope, depth)
        return False

    def safe_value(self, expr: ast.AST, scope: _Scope, depth: int = 0) -> bool:
        """True for a value that holds no env value of a name chosen at run
        time: a constant, one read of a constant name, or text built of them."""
        if depth > _DEPTH:
            return False
        if isinstance(expr, ast.Constant):
            return True
        if isinstance(expr, ast.JoinedStr):
            return all(self.safe_value(v, scope, depth + 1) for v in expr.values)
        if isinstance(expr, ast.FormattedValue):
            return self.safe_value(expr.value, scope, depth + 1)
        if isinstance(expr, ast.BinOp):
            return (self.safe_value(expr.left, scope, depth + 1)
                    and self.safe_value(expr.right, scope, depth + 1))
        if isinstance(expr, ast.Subscript):
            return _is_str(expr.slice) and bool(self.resolve(expr.value, scope) & _ENVIRON)
        if isinstance(expr, ast.Call):
            return self._safe_call_value(expr, scope, depth)
        if isinstance(expr, ast.Attribute):
            syms = self.resolve(expr, scope)
            return bool(syms) and all(s in _SAFE_CONSTANTS for s in syms)
        if isinstance(expr, ast.Name):
            bindings = self.lookup(expr.id, scope)
            return bool(bindings) and all(
                b.kind == "assign" and b.value is not None
                and self.safe_value(b.value, b.scope, depth + 1) for b in bindings
            )
        return False

    def _safe_call_value(self, expr: ast.Call, scope: _Scope, depth: int) -> bool:
        parts = [*expr.args, *(k.value for k in expr.keywords)]
        if not all(self.safe_value(p, scope, depth + 1) for p in parts[1:]):
            return False
        func = expr.func
        if (isinstance(func, ast.Attribute) and func.attr == "get" and expr.args
                and _is_str(expr.args[0]) and self.resolve(func.value, scope) & _ENVIRON):
            return True  # E.get("NAME", <default>)
        syms = self.resolve(func, scope)
        if syms == {"fn:os.getenv"} and expr.args and _is_str(expr.args[0]):
            return True
        if syms and syms <= {"builtin:str", "builtin:int"}:
            return all(self.safe_value(p, scope, depth + 1) for p in parts)
        return False

    def _call_env(self, expr: ast.Call, scope: _Scope, depth: int) -> _Env:
        func = self.resolve(expr.func, scope, depth + 1)
        fns = {s[3:] for s in func if s.startswith("fn:")}
        if func and all(s.startswith("fn:") for s in func) and fns <= _SEAM_FNS:
            ok = not expr.args and all(k.arg == "extra" for k in expr.keywords) and not any(
                self.mentions_whole(k.value, scope, depth + 1) for k in expr.keywords
            )
            return _Env("safe" if ok else "unknown")
        kw_extras = [(repr(k.arg), self._seg(k.value)) for k in expr.keywords if k.arg]
        kw_whole = any(self.mentions_whole(k.value, scope, depth + 1) for k in expr.keywords if k.arg)
        if func == {"builtin:dict"} and not kw_whole:
            unpacks = [k.value for k in expr.keywords if k.arg is None]
            inner = [self.env_class(v, scope, depth + 1) for v in [*expr.args, *unpacks]]
            if len(expr.args) > 1 or any(i.kind == "unknown" for i in inner):
                return _Env("unknown")
            if all(i.kind == "safe" for i in inner):
                return _Env("safe")
            return _Env("whole", [e for i in inner for e in i.extras] + kw_extras)
        is_copy = (isinstance(expr.func, ast.Attribute) and expr.func.attr == "copy"
                   and not expr.args and not expr.keywords)
        if is_copy or (fns & _COPIES and len(expr.args) == 1 and not expr.keywords):
            target = expr.func.value if is_copy else expr.args[0]  # type: ignore[union-attr]
            inner = self.env_class(target, scope, depth + 1)
            return inner if inner.kind != "whole" else _Env("whole", inner.extras)
        return _Env("unknown")

    def _dict_env(self, expr: ast.Dict, scope: _Scope, depth: int) -> _Env:
        pairs = [(k, v) for k, v in zip(expr.keys, expr.values, strict=True) if k is not None]
        unpacks = [v for k, v in zip(expr.keys, expr.values, strict=True) if k is None]
        if any(not _is_str(k) or self.mentions_whole(v, scope, depth + 1) for k, v in pairs):
            return _Env("unknown")
        inner = [self.env_class(v, scope, depth + 1) for v in unpacks]
        if any(i.kind == "unknown" for i in inner):
            return _Env("unknown")
        if all(i.kind == "safe" for i in inner):
            return _Env("safe")
        extras = [e for i in inner for e in i.extras]
        extras += [(self._seg(k), self._seg(v)) for k, v in pairs if k is not None]
        return _Env("whole", extras)

    # -- the spawns ---------------------------------------------------------

    def spawn_kind(self, call: ast.Call, scope: _Scope) -> str | None:
        """``"env"`` for a spawn that takes ``env=``, ``"no_env"`` for one that
        does not, and ``None`` for a call that starts no process."""
        if isinstance(call.func, ast.Attribute) and call.func.attr in _LOOP_SPAWNS:
            return "no_env"
        spawns = self.spawns(call.func, scope)
        if not spawns and self.fns(call.func, scope) & _FORWARDERS and call.args:
            spawns = self.spawns(call.args[0], scope)
        if spawns & _NO_ENV_SPAWNS:
            return "no_env"
        if spawns & _ENV_SPAWNS:
            return "env"
        return None

    def handed_on(self, node: ast.AST, scope: _Scope) -> bool:
        """True when *node* is a spawn or a spawn module that goes somewhere
        this check cannot follow: an argument, a return value, an attribute."""
        if not isinstance(node, ast.Name | ast.Attribute | ast.Subscript | ast.Call):
            return False
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            return False
        syms = self.resolve(node, scope)
        is_fn = bool(_spawn_names(syms))
        is_mod = bool(syms & _SPAWN_MODULES)
        if not (is_fn or is_mod):
            return False
        parent = self.parent.get(node)
        if (isinstance(parent, ast.Assign | ast.AnnAssign | ast.NamedExpr) and parent.value is node
                and not isinstance(scope.node, ast.ClassDef)):
            # An alias: the resolver follows it. In a class body the name is
            # an attribute, and ``self.<name>`` is out of the resolver's reach.
            targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
            if len(targets) == 1 and isinstance(targets[0], ast.Name):
                return False
        if isinstance(parent, ast.Call):
            if parent.func is node and is_fn:
                return False
            if (is_fn and parent.args and parent.args[0] is node
                    and self.fns(parent.func, scope) & _FORWARDERS):
                return False
            callee = self.resolve(parent.func, scope)
            if (is_mod and callee & {"builtin:getattr", "builtin:hasattr"}
                    and len(parent.args) >= 2 and parent.args[0] is node and _is_str(parent.args[1])):
                return False
        return not (is_mod and isinstance(parent, ast.Attribute) and parent.value is node)


def _spawn_names(symbols: frozenset[str]) -> set[str]:
    """The spawn functions in *symbols*: ``fn:<spawn>`` and ``partial:<spawn>``."""
    out: set[str] = set()
    for sym in symbols:
        head, _, name = sym.partition(":")
        if head in ("fn", "partial") and name in _SPAWNS:
            out.add(name)
    return out


def _seam_text(extras: list[tuple[str, str]]) -> str:
    if not extras:
        return "_child_env()"
    return "_child_env(extra={" + ", ".join(f"{k}: {v}" for k, v in extras) + "})"


def _stmt_first_line(stmt: ast.stmt) -> int:
    decorators = getattr(stmt, "decorator_list", [])
    return min([stmt.lineno, *(d.lineno for d in decorators)])


class _Plan:
    """The units of one text, each with its edits or the reason to refuse it."""

    def __init__(self, text: str, tree: ast.Module) -> None:
        self.text = text
        self.src = _Source(text)
        self.an = _Analysis(tree, self.src)
        self.units: dict[tuple[str, ...], _Unit] = {}
        unit_key = {id(s.node): s.key for s in self.an.scopes if isinstance(s.node, _DEFS)}
        for scope in self.an.scopes:
            key = unit_key[id(scope.unit)] if scope.unit is not None else ()
            for node in self.an.own[id(scope)]:
                if (isinstance(node, ast.Call)
                        and self.an.resolve(node.func, scope) & {"builtin:exec", "builtin:eval"}):
                    # Code in a string is out of the check's reach.
                    self._unit(key, scope.unit).refuse = "exec or eval runs code the check cannot read"
                if isinstance(node, ast.Call):
                    kind = self.an.spawn_kind(node, scope)
                    if kind is not None:
                        self._spawn(self._unit(key, scope.unit), node, kind, scope)
                if self.an.handed_on(node, scope):
                    self._unit(key, scope.unit).refuse = "a spawn goes where the check cannot follow"
        for unit in self.units.values():
            if unit.refuse is None and unit.edits:
                self._anchor_import(unit)

    def _unit(self, key: tuple[str, ...], node: ast.AST | None) -> _Unit:
        if key not in self.units:
            self.units[key] = _Unit(key, node)
        return self.units[key]

    def _spawn(self, unit: _Unit, call: ast.Call, kind: str, scope: _Scope) -> None:
        if kind == "no_env":
            unit.refuse = "a spawn that takes no env= gets the whole env"
            return
        env_kw = next((k for k in call.keywords if k.arg == "env"), None)
        if env_kw is None:
            parts: list[ast.AST] = [*call.args, *(k.value for k in call.keywords)]
            if any(k.arg is None for k in call.keywords):
                unit.refuse = "a spawn with no env= and a **kwargs that may hold one"
                return
            if not parts:
                # ``p()`` of a partial: put the keyword inside the parentheses.
                at = self.src.end(call) - 1
                if self.src.text[at: at + 1] != ")":
                    unit.refuse = "a spawn with no env= and no place to add it"
                    return
                unit.edits.append((at, at, "env=_child_env()"))
                return
            last = max(parts, key=lambda p: (p.end_lineno, p.end_col_offset))  # type: ignore[attr-defined]
            at = self.src.end(last)
            unit.edits.append((at, at, ", env=_child_env()"))
            return
        env = self.an.env_class(env_kw.value, scope)
        if env.kind == "safe":
            return
        if env.kind == "unknown":
            unit.refuse = "an env= that the check cannot prove"
            return
        b = env.binding
        if (b is not None and unit.node is not None and b.scope.unit is unit.node
                and isinstance(b.node, ast.Assign | ast.AnnAssign) and b.value is not None):
            if id(b.node) not in unit.edited_bindings:
                unit.edited_bindings.add(id(b.node))
                unit.edits.append((self.src.start(b.value), self.src.end(b.value),
                                   _seam_text(env.extras)))
            return
        unit.edits.append((self.src.start(env_kw.value), self.src.end(env_kw.value),
                           _seam_text(env.extras)))

    def _anchor_import(self, unit: _Unit) -> None:
        """Put the seam import before the first statement of the unit that
        changed, or that names ``_child_env`` already."""
        body = unit.node.body if unit.node is not None else self.an.tree.body  # type: ignore[attr-defined]
        first_edit = min(b for b, _e, _n in unit.edits)
        anchor = None
        for stmt in body:
            begin = self.src.line_start(_stmt_first_line(stmt))
            end = self.src.line_end(stmt.end_lineno or stmt.lineno)
            names_seam = any(isinstance(n, ast.Name) and n.id == "_child_env" for n in ast.walk(stmt))
            if begin <= first_edit < end or names_seam:
                anchor = stmt
                break
        if anchor is None:
            unit.refuse = "no statement to put the import before"
            return
        lineno = _stmt_first_line(anchor)
        at = self.src.line_start(lineno)
        line = self.src.text[at: self.src.line_end(lineno)]
        indent = line[: len(line) - len(line.lstrip(" \t"))]
        head = self.src.start(anchor) if lineno == anchor.lineno else None
        if head is not None and at + len(indent) != head:
            unit.refuse = "the statement shares its line with other code"
            return
        if head is None and not line[len(indent):].startswith("@"):
            unit.refuse = "the statement shares its line with other code"
            return
        unit.edits.append((at, at, f"{indent}{CHILD_ENV_IMPORT}{self.src.newline(lineno)}"))

    def stub(self, unit: _Unit) -> tuple[int, int, str] | None:
        """The edit that turns *unit* off: its body raises. None at module level."""
        fn = unit.node
        if not isinstance(fn, _DEFS):
            return None
        doc = ast.get_docstring(fn, clean=False)
        first = fn.body[1] if doc is not None and len(fn.body) > 1 else fn.body[0]
        if doc is not None and len(fn.body) == 1:
            return None
        begin = self.src.line_start(fn.lineno)
        end = self.src.line_end(fn.end_lineno or fn.lineno)
        line = self.src.line_start(first.lineno)
        stub = _refused_segment(
            self.src.text[begin:end], line - begin, self.src.text[line: self.src.start(first)],
            self.src.newline(first.lineno),
        )
        return begin, end, stub


def _apply_edits(text: str, edits: list[tuple[int, int, str]]) -> str:
    for begin, end, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        text = text[:begin] + new + text[end:]
    return text


def _overlap(edits: list[tuple[int, int, str]]) -> bool:
    ordered = sorted(edits, key=lambda e: (e[0], e[1]))
    return any(b2 < e1 or (b2 == b1 and e1 > b1) for (b1, e1, _n1), (b2, _e2, _n2)
               in itertools.pairwise(ordered))


def _refused_segment(segment: str, body_start: int, prefix: str, newline: str) -> str:
    """Keep the def line and the docstring, and make the body raise.

    The body starts at *body_start* in *segment*. *prefix* is the text before
    the first statement on its line: the indent, or a docstring and ``;``.
    """
    return segment[:body_start] + f"{prefix}raise RuntimeError({WRAPPER_REFUSED_TEXT!r}){newline}"


def _issue_keys(text: str) -> set[tuple[str, ...]] | None:
    tree = _parse(text)
    if tree is None:
        return None
    plan = _Plan(text, tree)
    return {k for k, u in plan.units.items() if u.refuse is not None or u.edits}


def unsafe_spawns(text: str) -> list[tuple[str, str]]:
    """Each unit of *text* with a spawn that does not get the one env:
    ``(tool, reason)``. A text that does not parse gives no item."""
    tree = _parse(text)
    if tree is None:
        return []
    plan = _Plan(text, tree)
    return [
        (u.name, u.refuse or "a spawn gets the whole env")
        for u in plan.units.values() if u.refuse is not None or u.edits
    ]


def spawning_units(text: str) -> list[str]:
    """The name of each unit of *text* that starts a process, safe or not."""
    tree = _parse(text)
    if tree is None:
        return []
    an = _Analysis(tree, _Source(text))
    keys: dict[int, str] = {
        id(s.node): ".".join(s.key) for s in an.scopes if isinstance(s.node, _DEFS)
    }
    out: list[str] = []
    for scope in an.scopes:
        name = keys[id(scope.unit)] if scope.unit is not None else MODULE_UNIT
        for node in an.own[id(scope)]:
            if isinstance(node, ast.Call) and an.spawn_kind(node, scope) and name not in out:
                out.append(name)
    return out


def upgrade_old_wrappers(
    text: str, *, refuse: bool = False
) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    """Give each spawn in *text* the ``child_env`` env.

    Returns ``(new_text, upgraded, refused)``. Each list holds ``(tool,
    skill)`` pairs. A unit that no edit can make safe goes to ``refused``. By
    default it stays as it is. With ``refuse=True`` its body becomes a
    ``raise``, for the in-memory import only. A module-level spawn cannot take
    a stub, so it stays, and the gate refuses the agent. Each byte outside a
    changed unit stays the same. Text that does not parse comes back as it is.
    """
    tree = _parse(text)
    if tree is None:
        return text, [], []
    plan = _Plan(text, tree)
    before = {k for k, u in plan.units.items() if u.refuse is not None or u.edits}
    fixed = [u for u in plan.units.values() if u.refuse is None and u.edits]
    refused = [u for u in plan.units.values() if u.refuse is not None]
    # Each upgrade must hold alone: it parses, it clears its own unit, and it
    # adds no new issue anywhere.
    for unit in list(fixed):
        after = None if _overlap(unit.edits) else _issue_keys(_apply_edits(text, unit.edits))
        if after is None or not after <= before - {unit.key}:
            fixed.remove(unit)
            refused.append(unit)
    # Then all of them together.
    while fixed:
        after = _issue_keys(_apply_edits(text, [e for u in fixed for e in u.edits]))
        if after is not None and after <= {u.key for u in refused}:
            break
        refused += fixed
        fixed = []
    edits = [e for u in fixed for e in u.edits]
    stubbed: list[tuple[int, int]] = []
    if refuse:
        for unit in sorted(refused, key=lambda u: len(u.key)):
            stub = plan.stub(unit)
            if stub is None or any(b <= stub[0] and stub[1] <= e for b, e in stubbed):
                continue
            stubbed.append((stub[0], stub[1]))
            edits.append(stub)
        # A fixed unit inside a stub is gone with it.
        def inside(e: tuple[int, int, str]) -> bool:
            return (e[0], e[1]) not in stubbed and any(b <= e[0] < en for b, en in stubbed)

        edits = [e for e in edits if not inside(e)]
        fixed = [u for u in fixed if not all(inside(e) for e in u.edits)]
    if _overlap(edits):
        edits = [e for e in edits if (e[0], e[1]) in stubbed] if refuse else []
        fixed = []
    return (
        _apply_edits(text, edits),
        [(u.name, u.skill) for u in fixed],
        [(u.name, u.skill) for u in refused],
    )
