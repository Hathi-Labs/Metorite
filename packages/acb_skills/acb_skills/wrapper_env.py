"""The env allowlist of each process spawn in an agent's ``agents.py`` (task 691).

Before WS-49 BH-1 the wrapper template of ``loader._sync_new_skills`` gave the
script the whole gateway env. A clone keeps such a wrapper until a person
edits it. So this module reads the code through ``ast`` and finds each call
that starts a process. It never looks for the names that the template used.

A spawn passes only on an allowlist (owner decision, 2026-11-29). Its
``env=`` is a ``child_env(...)`` call written at the spawn, or a name that
the same function sets once from such a call and uses for nothing but
``env=``. Each ``extra=`` value is a string constant, or one read of a
constant name from ``os.environ``. Any other env turns off the function that
holds the spawn. There is one exception: an old template shape, or a known
form of the whole env, is upgraded to the allowed form. A function with no
spawn is never changed.

The receiver of a call decides if the call is a spawn: ``subprocess``, ``os``,
``pty``, ``asyncio``, ``anyio`` and ``pexpect`` under any alias, the names
imported from them, and a partial of a spawn. A method of any other object (``client.run``) is never a
spawn.

This module holds no I/O. ``loader`` runs it at the import, in memory. Nothing
writes the clone. Fence: ``tests/unit/test_old_wrapper_upgrade.py``.
"""
from __future__ import annotations

import ast
import itertools
import re
from dataclasses import dataclass, field

from acb_common.brand import branded

#: What a refused tool says when the model calls it.
WRAPPER_REFUSED_TEXT = (
    branded("This tool is off. Its wrapper in agents.py passes the whole server "
    "environment to the script, and Metorite could not upgrade it. Edit the "
    "wrapper to use child_env (WS-49 BH-1).")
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
    "sys", "importlib", "pty", "copy", "acb_common", "acb_common.child_env", "anyio",
    "pexpect",
})
#: A spawn that takes ``env=``. The upgrade adds it.
_ENV_SPAWNS = frozenset({
    "subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call",
    "subprocess.check_output", "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell", "asyncio.subprocess.create_subprocess_exec",
    "asyncio.subprocess.create_subprocess_shell", "anyio.run_process", "anyio.open_process",
    "pexpect.run", "pexpect.spawn",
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
#: The one env call that the allowlist takes.
_SEAM = "fn:acb_common.child_env.child_env"
_ENVIRON = frozenset({"obj:os.environ", "obj:os.environb"})
#: A module that a function may only reach through an attribute. Passed as a
#: value, it can reach a spawn that this check cannot see.
_SPAWN_MODULES = frozenset({
    "mod:subprocess", "mod:asyncio", "mod:asyncio.subprocess", "mod:pty", "mod:os", "mod:sys",
    "mod:anyio", "mod:pexpect",
})
#: A method of an event loop that starts a process. The receiver is a loop
#: object that the resolver cannot follow, so the name alone decides.
_LOOP_SPAWNS = frozenset({"subprocess_exec", "subprocess_shell"})
_COPIES = frozenset({"copy.copy", "copy.deepcopy"})
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
_DEPTH = 16
_EXEC = frozenset({"builtin:exec", "builtin:eval"})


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


@dataclass(eq=False)
class _Unit:
    key: tuple[str, ...]
    node: ast.AST | None
    edits: list[tuple[int, int, str]] = field(default_factory=list)
    refuse: str | None = None
    edited_bindings: set[int] = field(default_factory=set)
    first_line: int = 0

    @property
    def line(self) -> int:
        """The line of the def, or of the first refused spawn at module level."""
        return self.node.lineno if isinstance(self.node, _DEFS) else self.first_line  # type: ignore[union-attr]

    @property
    def name(self) -> str:
        return ".".join(self.key) if self.key else MODULE_UNIT

    @property
    def skill(self) -> str:
        doc = ast.get_docstring(self.node, clean=False) if isinstance(self.node, _DEFS) else None
        match = _WRAPPER_DOC.match(doc or "")
        return match.group("skill") if match else "?"

    @property
    def auto_sync(self) -> bool:
        return _is_auto_sync(self.node)


def _is_auto_sync(node: ast.AST | None) -> bool:
    """True for a function that the auto-sync of the loader wrote.

    Every template version in the git history of ``_sync_new_skills`` (shape
    A, the two forms of shape B, and the current one) writes two marks. One is
    the docstring ``Run <stem> (<skill>). Pass CLI args as strings.``. The
    other is the pair of lines ``import asyncio as _a`` and
    ``_d = _P(__file__).parent.resolve()``. One mark is enough, so a person
    may edit the docstring or the imports and the function is still seen. A
    function with neither mark is not an auto-sync wrapper.
    """
    if not isinstance(node, _DEFS):
        return False
    if _WRAPPER_DOC.match(ast.get_docstring(node, clean=False) or ""):
        return True
    nodes = list(ast.walk(node))
    alias = any(isinstance(n, ast.Import) and any(a.name == "asyncio" and a.asname == "_a"
                                                  for a in n.names) for n in nodes)
    here = any(isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "_d"
               and ast.unparse(n.value) == "_P(__file__).parent.resolve()" for n in nodes)
    return alias and here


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
        # The cache holds a fail-closed value while its entry is in work, so a
        # cycle (``a = b`` and ``b = a``) ends at once.
        self._reads: dict[tuple[str, int], bool] = {}
        self._resolved: dict[tuple[int, int], frozenset[str]] = {}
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
        """A name from ``from m import *``. The check cannot tell which star
        import gives the name, so each one is a candidate."""
        found = [_Binding("import", self.module, symbol=_symbol(f"{m}.{name}"))
                 for m in self.module.star_modules]
        return found or None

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

    # -- the allowlist -----------------------------------------------------

    def _seg(self, node: ast.AST) -> str:
        return self.src.segment(node)

    def allowed_value(self, expr: ast.AST, scope: _Scope) -> bool:
        """A value that ``extra=`` may take: a string constant, ``None``, or
        one read of a constant name: a subscript of ``os.environ``, its
        ``get``, or ``os.getenv``. An f-string is out, because each of its
        parts is a value of the run."""
        if isinstance(expr, ast.Constant):
            return expr.value is None or type(expr.value) is str
        if isinstance(expr, ast.Subscript):
            return _is_str(expr.slice) and bool(self.resolve(expr.value, scope) & _ENVIRON)
        if not (isinstance(expr, ast.Call) and expr.args and _is_str(expr.args[0])
                and len(expr.args) <= 2 and not expr.keywords):
            return False
        if len(expr.args) == 2 and not (isinstance(expr.args[1], ast.Constant)
                                        and self.allowed_value(expr.args[1], scope)):
            return False
        func = expr.func
        if isinstance(func, ast.Attribute) and func.attr == "get":
            return bool(self.resolve(func.value, scope) & _ENVIRON)
        return self.resolve(func, scope) == {"fn:os.getenv"}

    def _allowed_extras(self, pairs: list[tuple[ast.AST | None, ast.AST]], scope: _Scope) -> bool:
        return all(k is not None and _is_str(k) and self.allowed_value(v, scope) for k, v in pairs)

    def allowed_call(self, expr: ast.AST, scope: _Scope) -> bool:
        """Rule (a): ``child_env()`` or ``child_env(extra={<str>: <value>})``,
        written at the place, with ``child_env`` from the seam."""
        if not (isinstance(expr, ast.Call) and self.resolve(expr.func, scope) == {_SEAM}
                and not expr.args):
            return False
        if not expr.keywords:
            return True
        if len(expr.keywords) != 1 or expr.keywords[0].arg != "extra":
            return False
        extra = expr.keywords[0].value
        return isinstance(extra, ast.Dict) and self._allowed_extras(
            list(zip(extra.keys, extra.values, strict=True)), scope
        )

    def env_only_name(self, name: str, scope: _Scope, unit: ast.AST | None) -> list[_Binding] | None:
        """The one binding of *name* when it is a local of *unit*, set once,
        and loaded only as the ``env=`` of a spawn in *unit*. Else ``None``."""
        bindings = self.lookup(name, scope)
        if unit is None or not bindings or len(bindings) != 1 or bindings[0].kind != "assign":
            return None
        home = next((s for s in self.scopes if s.node is unit), None)
        if home is None or home.names.get(name) is not bindings:
            return None  # a global, or a name of another scope
        for other in self.scopes:
            for node in self.own[id(other)]:
                if not (isinstance(node, ast.Name) and node.id == name
                        and self.lookup(name, other) is bindings):
                    continue
                if not isinstance(node.ctx, ast.Load):
                    continue  # the one Assign target
                kw = self.parent.get(node)
                call = self.parent.get(kw) if isinstance(kw, ast.keyword) else None
                if not (isinstance(call, ast.Call) and kw.arg == "env"  # type: ignore[union-attr]
                        and other.unit is unit and self.spawn_kind(call, other)):
                    return None
        return bindings

    def reads_only(self, name: str, bindings: list[_Binding]) -> bool:
        """True when no load of the variable can change its keys.

        A load may be the ``env=`` of a spawn, or an operand that a known form
        of the whole env copies: a ``**`` unpack, ``dict(...)``, ``.copy()``,
        ``copy.copy(...)`` or ``|``. Any other load (a subscript store, a
        method, an alias, an argument) can add a key, and an upgrade would lose
        it. So the name is not upgraded.
        """
        key = (name, id(bindings))
        if key not in self._reads:
            self._reads[key] = all(
                self._copy_or_env(node, scope)
                for scope in self.scopes for node in self.own[id(scope)]
                if isinstance(node, ast.Name) and node.id == name
                and isinstance(node.ctx, ast.Load) and self.lookup(name, scope) is bindings
            )
        return self._reads[key]

    def _copy_or_env(self, node: ast.Name, scope: _Scope) -> bool:
        parent = self.parent.get(node)
        outer = self.parent.get(parent) if parent is not None else None
        if isinstance(parent, ast.keyword):
            return (parent.arg == "env" and isinstance(outer, ast.Call)
                    and self.spawn_kind(outer, scope) is not None)
        if isinstance(parent, ast.Dict):
            return any(k is None and v is node for k, v in zip(parent.keys, parent.values, strict=True))
        if isinstance(parent, ast.BinOp):
            return isinstance(parent.op, ast.BitOr)
        if isinstance(parent, ast.Attribute):
            return (parent.attr == "copy" and isinstance(outer, ast.Call) and outer.func is parent
                    and not outer.args and not outer.keywords)
        if isinstance(parent, ast.Call) and parent.args[:1] == [node] and len(parent.args) == 1:
            callee = self.resolve(parent.func, scope)
            return callee == {"builtin:dict"} or (bool(callee) and callee <= {f"fn:{c}" for c in _COPIES})
        return False

    def whole_extras(self, expr: ast.AST, scope: _Scope, depth: int = 0) -> list[tuple[str, str]] | None:
        """The extras of a known form of the whole env, as source text, when
        each one is an allowed value. ``None`` for any other form."""
        if depth > _DEPTH:
            return None
        if isinstance(expr, ast.Constant) and expr.value is None:
            return []
        if not isinstance(expr, ast.Name) and self.resolve(expr, scope) & _ENVIRON:
            return []
        if isinstance(expr, ast.Name):
            bindings = self.lookup(expr.id, scope)
            if not bindings or len(bindings) != 1:
                return None
            b = bindings[0]
            if b.kind == "import":
                return [] if b.symbol in _ENVIRON else None
            if b.kind == "assign" and b.value is not None and self.reads_only(expr.id, bindings):
                return self.whole_extras(b.value, b.scope, depth + 1)
            return None
        if isinstance(expr, ast.Dict):
            unpacks = [v for k, v in zip(expr.keys, expr.values, strict=True) if k is None]
            pairs = [(k, v) for k, v in zip(expr.keys, expr.values, strict=True) if k is not None]
            if len(unpacks) != 1 or not self._allowed_extras(pairs, scope):
                return None
            inner = self.whole_extras(unpacks[0], scope, depth + 1)
            return None if inner is None else inner + [(self._seg(k), self._seg(v)) for k, v in pairs]
        if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.BitOr):
            left = self.whole_extras(expr.left, scope, depth + 1)
            right = self.whole_extras(expr.right, scope, depth + 1)
            sides = []
            for side, extras in ((expr.left, left), (expr.right, right)):
                if extras is not None:
                    sides.append(extras)
                elif isinstance(side, ast.Dict) and self._allowed_extras(
                        list(zip(side.keys, side.values, strict=True)), scope):
                    sides.append([(self._seg(k), self._seg(v)) for k, v in zip(side.keys, side.values, strict=True)])
                else:
                    return None
            return sides[0] + sides[1] if left is not None or right is not None else None
        if isinstance(expr, ast.Call):
            return self._whole_call_extras(expr, scope, depth)
        return None

    def _whole_call_extras(self, expr: ast.Call, scope: _Scope, depth: int) -> list[tuple[str, str]] | None:
        func = self.resolve(expr.func, scope)
        is_copy = (isinstance(expr.func, ast.Attribute) and expr.func.attr == "copy"
                   and not expr.args and not expr.keywords)
        if is_copy:
            return self.whole_extras(expr.func.value, scope, depth + 1)  # type: ignore[union-attr]
        if func & {f"fn:{c}" for c in _COPIES} and len(expr.args) == 1 and not expr.keywords:
            return self.whole_extras(expr.args[0], scope, depth + 1)
        if func == {"builtin:dict"} and len(expr.args) == 1:
            inner = self.whole_extras(expr.args[0], scope, depth + 1)
            if inner is None or any(k.arg is None or not self.allowed_value(k.value, scope)
                                    for k in expr.keywords):
                return None
            return inner + [(repr(k.arg), self._seg(k.value)) for k in expr.keywords]
        return None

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


def _refuse(unit: _Unit, reason: str, at: ast.AST | None) -> None:
    """Mark *unit* refused. The first reason and its line win."""
    if unit.refuse is None:
        unit.refuse = reason
    if not unit.first_line:
        unit.first_line = getattr(at, "lineno", 0)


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
        execs: dict[tuple[str, ...], tuple[ast.AST | None, ast.AST]] = {}
        reach: set[tuple[str, ...]] = set()
        for scope in self.an.scopes:
            key = unit_key[id(scope.unit)] if scope.unit is not None else ()
            for node in self.an.own[id(scope)]:
                if isinstance(node, ast.Name | ast.Attribute | ast.Subscript | ast.Call):
                    syms = self.an.resolve(node, scope)
                    if syms & (_SPAWN_MODULES | _ENVIRON) or _spawn_names(syms):
                        reach.add(key)
                if isinstance(node, ast.Call):
                    if self.an.resolve(node.func, scope) & _EXEC:
                        execs.setdefault(key, (scope.unit, node))
                    kind = self.an.spawn_kind(node, scope)
                    if kind is not None:
                        reach.add(key)
                        self._spawn(self._unit(key, scope.unit), node, kind, scope)
                if self.an.handed_on(node, scope):
                    _refuse(self._unit(key, scope.unit), "a spawn goes where the check cannot follow", node)
        for key, (unit_node, call) in execs.items():
            if key in reach:
                # Code in a string is out of the check's reach, and this
                # function reaches a spawn with its own text.
                _refuse(self._unit(key, unit_node), "exec or eval beside a spawn", call)
        for unit in self.units.values():
            if unit.refuse is None and unit.edits:
                self._anchor_import(unit)

    def _unit(self, key: tuple[str, ...], node: ast.AST | None) -> _Unit:
        if key not in self.units:
            self.units[key] = _Unit(key, node)
        return self.units[key]

    def _spawn(self, unit: _Unit, call: ast.Call, kind: str, scope: _Scope) -> None:
        if not unit.first_line:
            unit.first_line = call.lineno
        if kind == "no_env":
            _refuse(unit, "a spawn that takes no env= gets the whole env", call)
            return
        callee = self.an.resolve(call.func, scope)
        if len(callee) > 1:
            # Two star imports, or a rebound name: an edit could break a
            # call that is not a spawn, so the function is off.
            _refuse(unit, "the callee of a spawn is not certain", call)
            return
        env_kw = next((k for k in call.keywords if k.arg == "env"), None)
        if env_kw is None:
            parts: list[ast.AST] = [*call.args, *(k.value for k in call.keywords)]
            if any(k.arg is None for k in call.keywords):
                _refuse(unit, "a spawn with no env= and a **kwargs that may hold one", call)
                return
            if not parts:
                # ``p()`` of a partial: put the keyword inside the parentheses.
                at = self.src.end(call) - 1
                if self.src.text[at: at + 1] != ")":
                    _refuse(unit, "a spawn with no env= and no place to add it", call)
                    return
                unit.edits.append((at, at, "env=_child_env()"))
                return
            last = max(parts, key=lambda p: (p.end_lineno, p.end_col_offset))  # type: ignore[attr-defined]
            at = self.src.end(last)
            unit.edits.append((at, at, ", env=_child_env()"))
            return
        value = env_kw.value
        if self.an.allowed_call(value, scope):
            return  # rule (a)
        if isinstance(value, ast.Name):
            local = self.an.env_only_name(value.id, scope, unit.node)
            if local is not None and self.an.allowed_call(local[0].value, local[0].scope):  # type: ignore[arg-type]
                return  # rule (b)
        extras = self.an.whole_extras(value, scope)
        if extras is None:
            _refuse(unit, "an env= that is not on the allowlist", call)
            return
        b = local[0] if isinstance(value, ast.Name) and local is not None else None
        if b is not None and isinstance(b.node, ast.Assign | ast.AnnAssign) and b.value is not None:
            # The old template shape A: upgrade the one binding in place.
            if id(b.node) not in unit.edited_bindings:
                unit.edited_bindings.add(id(b.node))
                unit.edits.append((self.src.start(b.value), self.src.end(b.value), _seam_text(extras)))
            return
        unit.edits.append((self.src.start(value), self.src.end(value), _seam_text(extras)))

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
            _refuse(unit, "no statement to put the import before", None)
            return
        lineno = _stmt_first_line(anchor)
        at = self.src.line_start(lineno)
        line = self.src.text[at: self.src.line_end(lineno)]
        indent = line[: len(line) - len(line.lstrip(" \t"))]
        head = self.src.start(anchor) if lineno == anchor.lineno else None
        if head is not None and at + len(indent) != head:
            _refuse(unit, "the statement shares its line with other code", anchor)
            return
        if head is None and not line[len(indent):].startswith("@"):
            _refuse(unit, "the statement shares its line with other code", anchor)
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


@dataclass(frozen=True)
class Refusal:
    """A function that is off the allowlist, for the log line."""

    tool: str
    skill: str
    line: int
    reason: str


@dataclass(frozen=True)
class GateResult:
    """What the gate makes of one text."""

    text: str
    upgraded: list[tuple[str, str]]
    refused: list[Refusal]


def check(text: str, *, refuse: bool = False, auto_sync_only: bool = False) -> GateResult:
    """Give each spawn in *text* the ``child_env`` env.

    An old template shape or a known form of the whole env is upgraded. A
    unit that no edit puts on the allowlist goes to ``refused``. With
    ``refuse=True`` (the enforce mode of the gate) its body becomes a
    ``raise``, for the in-memory import only. Else it stays as it is. A
    module-level spawn cannot take a stub, so it stays, and the gate refuses
    the agent in enforce mode.

    With ``auto_sync_only=True`` (the shadow mode) only an auto-sync wrapper
    (``_is_auto_sync``) is upgraded. Each other unit with an issue goes to
    ``refused`` and stays as it is. Each byte outside a changed unit stays the
    same. Text that does not parse comes back as it is.
    """
    tree = _parse(text)
    if tree is None:
        return GateResult(text, [], [])
    plan = _Plan(text, tree)
    before = {k for k, u in plan.units.items() if u.refuse is not None or u.edits}
    fixed = [u for u in plan.units.values() if u.refuse is None and u.edits]
    refused = [u for u in plan.units.values() if u.refuse is not None]
    if auto_sync_only:
        for unit in [u for u in fixed if not u.auto_sync]:
            _refuse(unit, "a spawn gets the whole env, and shadow mode rewrites only "
                          "auto-sync wrappers", None)
            fixed.remove(unit)
            refused.append(unit)
    # Each upgrade must hold alone: it parses, it clears its own unit, and it
    # adds no new issue anywhere.
    for unit in list(fixed):
        after = None if _overlap(unit.edits) else _issue_keys(_apply_edits(text, unit.edits))
        if after is None or not after <= before - {unit.key}:
            fixed.remove(unit)
            _refuse(unit, "the upgrade does not hold", None)
            refused.append(unit)
    # Then all of them together.
    while fixed:
        after = _issue_keys(_apply_edits(text, [e for u in fixed for e in u.edits]))
        if after is not None and after <= {u.key for u in refused}:
            break
        for unit in fixed:
            _refuse(unit, "the upgrades do not hold together", None)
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
    return GateResult(
        _apply_edits(text, edits),
        [(u.name, u.skill) for u in fixed],
        [Refusal(u.name, u.skill, u.line, u.refuse or "a spawn gets the whole env") for u in refused],
    )


def upgrade_old_wrappers(
    text: str, *, refuse: bool = False
) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    """``check`` as ``(new_text, upgraded, refused)``, each list of ``(tool,
    skill)`` pairs."""
    result = check(text, refuse=refuse)
    return result.text, result.upgraded, [(r.tool, r.skill) for r in result.refused]
