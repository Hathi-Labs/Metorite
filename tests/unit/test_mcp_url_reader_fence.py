"""No route and no skill returns the raw URL of an MCP server (task 5154, review P4).

INT-SEC-1a. An MCP server URL can hold a key, so a reader that a person sees
shows ``acb_common.url_mask.mask_server_url`` of it. This fence reads the
source of ``apps/services/gateway/gateway/routes/`` and ``packages/acb_skills/``
with ``ast``, and refuses a raw read of a server URL in a returned value or in
a response value:

* ``<server>.url``, where ``<server>`` is a name such as ``server``, ``srv``,
  ``stored`` or ``existing``, or a name that ends with ``_server``;
* ``<x>.provider_meta["url"]`` and ``<x>.provider_meta.get("url")``;
* a text method on one of the two above, such as ``server.url.rstrip("/")``
  (each method but the ones in :data:`_NOT_TEXT_METHODS`);
* a local name that the same function set from one of the above;
* a whole object that holds the URL, as the whole value of a sink:
  ``<x>.provider_meta``, ``**<x>.provider_meta``, ``dict(<x>.provider_meta)``,
  ``asdict(server)``, ``replace(server)``, ``jsonable_encoder(server)``,
  ``Model.model_validate(server)``, ``server.model_dump()`` and
  ``server.__dict__``. A copy, a dump and ``__dict__`` read a server
  under each local name of :data:`_SERVER_NAME`, under an attribute of
  :data:`_SERVER_OBJECT_NAME`, and under the loop name of a comprehension
  over a server-like name (``[asdict(x) for x in servers]``). A bare
  server name counts in a ``return`` of a public function only
  (``return server``), and only for the names of
  :data:`_SERVER_OBJECT_NAME`. A list, a tuple, a set, a ``*`` or a
  comprehension of one counts too.

A response value is a value of a ``dict`` literal, a keyword of ``dict(...)``,
a keyword of a call to a name that ends with ``Out`` or ``Response``, or an
argument of ``HTTPException(...)`` (by place or by keyword, also inside an
f-string). A read inside ``mask_server_url(...)`` is allowed. A read inside
another call is an argument, not the returned value, so the fence does not
count it. A ``dict`` literal that becomes a new ``provider_meta`` (the
``provider_meta=`` keyword of a call, direct or through one local name) is a
store write, not a response, so its values are not read.

The run paths send to the full URL, and no person sees their value. They are
allowed by name: :data:`ALLOWED_PATHS` (outside the two roots, listed so a
move into a root keeps them allowed) and :data:`ALLOWED_FUNCTIONS`.

What this fence CANNOT see (advisory beyond it):

* a server object under another name (``x.url``), or a server URL under
  another attribute name;
* a value that goes through a helper that returns it unchanged
  (``{"url": same(server.url)}``);
* a taint through more than one function, a ``global``, an attribute, a
  container, or a ``yield``;
* ``provider_meta`` or a server copied to another name first
  (``meta = row.provider_meta``), and a whole object inside a larger
  expression (``[server][0]``);
* a server object as a ``dict`` value or a keyword (``{"server": server}``),
  a bare server object under ``s``, ``stored`` or ``existing`` or a loop
  name, a copy of ``<x>.s``, ``<x>.stored`` or ``<x>.existing``, a copy in
  a ``for`` loop or through ``list(...)``, and a ``return``
  of a server object from a private helper (``_server``). These names often
  hold a text name or another row, and a helper hands the object to a caller
  that the fence reads;
* a raw URL in a log line, a text template, or the message of an exception
  other than ``HTTPException``.

Hermetic. Each source in the self-tests below is made up.
"""
from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
SCAN_ROOTS = (
    _ROOT / "apps" / "services" / "gateway" / "gateway" / "routes",
    _ROOT / "packages" / "acb_skills",
)
#: The run paths outside the two roots. Each sends to the full URL.
ALLOWED_PATHS = frozenset({
    "apps/services/orchestrator/orchestrator/_tool_injection.py",
    "apps/services/orchestrator/orchestrator/_maf_mcp.py",
    "apps/services/gateway/gateway/connections/mcp_tools.py",
    "apps/services/gateway/gateway/connections/mcp.py",
    "apps/services/gateway/gateway/connections/mcp_oauth.py",
})
#: The run paths inside the two roots, by function name.
ALLOWED_FUNCTIONS = frozenset({
    # The Test with the stored headers: the handshake gets the full URL.
    "run_stored_mcp_test",
    # OAuth discover: the start, the client and the callback read the URL.
    "start_mcp_oauth",
    "mcp_oauth_client",
    "mcp_oauth_callback",
})
_SERVER_NAME = re.compile(
    r"^(?:s|srv|server|servers|stored|existing|mcp_server|stored_server)$"
    r"|_(?:server|srv)$")
#: The names of a whole server object, for the whole-object rule. ``s``,
#: ``stored`` and ``existing`` often hold another value, so they are not here.
_SERVER_OBJECT_NAME = re.compile(
    r"^(?:srv|server|servers|mcp_server|stored_server)$|_(?:server|srv)$")
_MASK_CALL = "mask_server_url"
_RESPONSE_CALL = re.compile(r"(?:Out|Response)$")
_HTTP_ERROR_CALL = re.compile(r"HTTPException$")
#: A method of a text that returns no part of it. A call of any other method
#: on a raw read is raw.
_NOT_TEXT_METHODS = frozenset({
    "startswith", "endswith", "count", "find", "rfind", "index", "rindex",
    "isalnum", "isalpha", "isascii", "isdigit", "islower", "isspace", "isupper",
})
#: A call that copies a whole object, with the object as its first argument.
#: ``model_validate`` counts as a function and as a method
#: (``Model.model_validate(server)``).
_COPY_CALLS = frozenset({
    "asdict", "astuple", "copy", "deepcopy", "dict", "jsonable_encoder",
    "model_validate", "replace", "vars",
})
#: A method that returns a whole object as data.
_DUMP_METHODS = frozenset({"copy", "dict", "json", "model_dump", "model_dump_json"})


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _is_server(node: ast.expr) -> bool:
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return bool(_SERVER_NAME.search(node.id))
    if isinstance(node, ast.Attribute):
        return bool(_SERVER_NAME.search(node.attr))
    return False


def _is_meta(node: ast.expr) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr == "provider_meta") or (
        isinstance(node, ast.Name) and node.id == "provider_meta")


def _is_url_key(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and node.value == "url"


def _is_raw_read(node: ast.AST, tainted: set[str]) -> bool:
    if isinstance(node, ast.Attribute) and node.attr == "url":
        return _is_server(node.value)
    if isinstance(node, ast.Subscript):
        return _is_meta(node.value) and _is_url_key(node.slice)
    if isinstance(node, ast.Call):
        func = node.func
        return (isinstance(func, ast.Attribute) and func.attr == "get"
                and _is_meta(func.value) and bool(node.args) and _is_url_key(node.args[0]))
    return isinstance(node, ast.Name) and node.id in tainted


def _holds_raw(expr: ast.AST, tainted: set[str]) -> bool:
    """True when *expr* holds a raw read outside a call (see the module text)."""
    if _is_raw_read(expr, tainted):
        return True
    if isinstance(expr, ast.Call):
        func = expr.func
        if (isinstance(func, ast.Attribute) and func.attr not in _NOT_TEXT_METHODS
                and _holds_raw(func.value, tainted)):
            return True  # a text method on a raw read: server.url.rstrip("/")
        name = _call_name(expr)
        if name not in ("str", "format", "repr"):
            return False  # mask_server_url(...), or an argument of another call
    if isinstance(expr, ast.Lambda | ast.FunctionDef | ast.AsyncFunctionDef | ast.Dict):
        return False  # a dict is a sink of its own, so it is read once
    return any(_holds_raw(child, tainted) for child in ast.iter_child_nodes(expr))


def _is_server_object(node: ast.expr) -> bool:
    if isinstance(node, ast.Subscript):
        node = node.value
    return isinstance(node, ast.Name) and bool(_SERVER_OBJECT_NAME.search(node.id))


def _loop_names(fn: ast.AST) -> frozenset[str]:
    """The loop names of each comprehension of *fn* over a server-like name.

    A comprehension over a loop name of an outer one counts too."""
    names: set[str] = set()
    comps = [n for n in ast.walk(fn)
             if isinstance(n, ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp)]
    changed = True
    while changed:
        changed = False
        for comp in comps:
            for gen in comp.generators:
                over = gen.iter
                if not (_is_server(over) or (
                        isinstance(over, ast.Name) and over.id in names)):
                    continue
                for target in ast.walk(gen.target):
                    if isinstance(target, ast.Name) and target.id not in names:
                        names.add(target.id)
                        changed = True
    return frozenset(names)


def _copied_server(node: ast.expr, loop: frozenset[str]) -> bool:
    """True when *node*, copied or dumped whole, is a server object.

    A local name of :data:`_SERVER_NAME`, a loop name of :func:`_loop_names`,
    and an attribute of :data:`_SERVER_OBJECT_NAME` (``self.mcp_server``). An
    attribute ``.stored`` often holds another row, so it does not count."""
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return bool(_SERVER_NAME.search(node.id)) or node.id in loop
    if isinstance(node, ast.Attribute):
        return bool(_SERVER_OBJECT_NAME.search(node.attr))
    return False


def _whole_raw(expr: ast.AST, *, bare: bool,
               loop: frozenset[str] = frozenset()) -> bool:
    """True when *expr* is a whole object that holds the URL (see the module text).

    With *bare*, a bare server object name counts too. *loop* holds the loop
    names of :func:`_loop_names`."""
    if _is_meta(expr) or (bare and _is_server_object(expr)):
        return True
    if isinstance(expr, ast.List | ast.Tuple | ast.Set):
        return any(_whole_raw(elt, bare=bare, loop=loop) for elt in expr.elts)
    if isinstance(expr, ast.ListComp | ast.SetComp | ast.GeneratorExp):
        return _whole_raw(expr.elt, bare=bare, loop=loop)
    if isinstance(expr, ast.DictComp):
        return _whole_raw(expr.value, bare=bare, loop=loop)
    if isinstance(expr, ast.Starred):
        return _whole_raw(expr.value, bare=bare, loop=loop)
    if isinstance(expr, ast.BoolOp):
        return any(_whole_raw(v, bare=bare, loop=loop) for v in expr.values)
    if isinstance(expr, ast.IfExp):
        return (_whole_raw(expr.body, bare=bare, loop=loop)
                or _whole_raw(expr.orelse, bare=bare, loop=loop))
    if isinstance(expr, ast.Attribute) and expr.attr == "__dict__":
        return _copied_server(expr.value, loop) or _whole_raw(
            expr.value, bare=True, loop=loop)
    if isinstance(expr, ast.Call):
        func = expr.func
        if isinstance(func, ast.Attribute) and func.attr in _DUMP_METHODS:
            return _copied_server(func.value, loop) or _whole_raw(
                func.value, bare=True, loop=loop)
        if _call_name(expr) in _COPY_CALLS and expr.args:
            return _copied_server(expr.args[0], loop) or _whole_raw(
                expr.args[0], bare=True, loop=loop)
    return False


def _meta_writes(fn: ast.AST) -> set[int]:
    """The ``dict`` literals of *fn* that become a new ``provider_meta``."""
    names: set[str] = set()
    found: set[int] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "provider_meta":
                    if isinstance(kw.value, ast.Dict):
                        found.add(id(kw.value))
                    elif isinstance(kw.value, ast.Name):
                        names.add(kw.value.id)
    for node in ast.walk(fn):
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict)
                and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in names):
            found.add(id(node.value))
    return found


def _sinks(fn: ast.AST) -> Iterator[tuple[ast.expr, bool]]:
    """The returned values and the response values of *fn*, not of a nested def.

    Each comes with True when it is a returned value."""
    skip = _meta_writes(fn)
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        if isinstance(node, ast.Return) and node.value is not None:
            yield node.value, True
        elif isinstance(node, ast.Dict) and id(node) not in skip:
            yield from ((v, False) for v in node.values if v is not None)
        elif isinstance(node, ast.Call) and (
                _call_name(node) == "dict" or _RESPONSE_CALL.search(_call_name(node))):
            yield from ((k.value, False) for k in node.keywords)
        elif isinstance(node, ast.Call) and _HTTP_ERROR_CALL.search(_call_name(node)):
            yield from ((a, False) for a in node.args)
            yield from ((k.value, False) for k in node.keywords)
        stack.extend(ast.iter_child_nodes(node))


def _tainted(fn: ast.AST) -> set[str]:
    """The local names that *fn* sets from a raw read, to a fixed point."""
    names: set[str] = set()
    assigns = [n for n in ast.walk(fn) if isinstance(n, ast.Assign | ast.AnnAssign)]
    changed = True
    while changed:
        changed = False
        for node in assigns:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None or not _holds_raw(node.value, names):
                continue
            for target in targets:
                if isinstance(target, ast.Name) and target.id not in names:
                    names.add(target.id)
                    changed = True
    return names


def raw_reads(source: str, filename: str = "<src>") -> list[str]:
    """Each raw server URL that *source* returns, as ``file:line in function``."""
    tree = ast.parse(source, filename=filename)
    found: list[str] = []
    scopes: list[ast.AST] = [tree]
    scopes += [n for n in ast.walk(tree)
               if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    for scope in scopes:
        name = getattr(scope, "name", "<module>")
        if name in ALLOWED_FUNCTIONS:
            continue
        tainted = _tainted(scope) if scope is not tree else set()
        loop = _loop_names(scope)
        public = not name.startswith("_")
        for sink, returned in _sinks(scope):
            if _holds_raw(sink, tainted) or _whole_raw(
                    sink, bare=returned and public, loop=loop):
                found.append(f"{filename}:{sink.lineno} in {name}")
    return found


def _scanned_files() -> list[Path]:
    files: list[Path] = []
    for root in SCAN_ROOTS:
        files += sorted(root.rglob("*.py"))
    return [f for f in files
            if f.relative_to(_ROOT).as_posix() not in ALLOWED_PATHS]


# ── The fence ────────────────────────────────────────────────────────────────


def test_no_route_or_skill_returns_a_raw_server_url() -> None:
    found: list[str] = []
    for path in _scanned_files():
        rel = path.relative_to(_ROOT).as_posix()
        found += raw_reads(path.read_text(encoding="utf-8"), rel)
    assert not found, (
        "A route or a skill returns the raw URL of an MCP server. The URL can "
        "hold a key. Return acb_common.url_mask.mask_server_url(...) of it:\n"
        + "\n".join(found))


def test_the_scan_reads_files() -> None:
    files = _scanned_files()
    assert len(files) > 50
    rel = {f.relative_to(_ROOT).as_posix() for f in files}
    assert "apps/services/gateway/gateway/routes/integrations.py" in rel


def test_each_allowed_path_exists() -> None:
    for rel in ALLOWED_PATHS:
        assert (_ROOT / rel).is_file(), f"{rel} moved: update ALLOWED_PATHS"


def test_each_allowed_function_exists_in_a_scanned_file() -> None:
    defined: set[str] = set()
    for path in _scanned_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defined |= {n.name for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}
    missing = ALLOWED_FUNCTIONS - defined
    assert not missing, missing


# ── The detector (self-tests) ────────────────────────────────────────────────


@pytest.mark.parametrize("source", [
    "def f(server):\n    return {'url': server.url}\n",
    "def f(srv):\n    return srv.url\n",
    "def f(stored):\n    return [{'name': 'a', 'url': str(stored.url)}]\n",
    "def f(existing):\n    return {'url': f'{existing.url}'}\n",
    "def f(row):\n    return {'url': row.provider_meta['url']}\n",
    "def f(row):\n    return {'url': row.provider_meta.get('url') or ''}\n",
    "def f(server):\n    url = server.url\n    return {'url': url}\n",
    "def f(server):\n    a = server.url\n    b = a\n    return b\n",
    "def f(servers):\n    return {'url': servers[0].url}\n",
    "def f(self):\n    return {'url': self.mcp_server.url}\n",
    "def f(server):\n    return dict(url=server.url)\n",
    "def f(server):\n    return McpServerOut(url=server.url)\n",
    "def f(server):\n    return JSONResponse(content=server.url)\n",
    "def f(srvs):\n    return [{'url': s.url} for s in srvs]\n",
    # Review round 3: a text method on a raw read, and a name set from it.
    "def f(server):\n    return {'url': server.url.rstrip('/')}\n",
    "def f(server):\n    return {'url': server.url.strip().lower()}\n",
    "def f(server):\n    url = server.url.rstrip('/')\n    return {'url': url}\n",
    "def f(row):\n    return {'url': row.provider_meta.get('url', '').strip()}\n",
    # Review round 3: HTTPException, by keyword, by place and in an f-string.
    "def f(server):\n    raise HTTPException(status_code=502, detail=server.url)\n",
    "def f(server):\n    raise HTTPException(502, server.url)\n",
    "def f(server):\n    raise HTTPException(502, detail=f'no answer from {server.url}')\n",
    "def f(server):\n    raise HTTPException(502, f'no answer from {server.url}')\n",
    "def f(server):\n    raise fastapi.HTTPException(502, detail=str(server.url))\n",
    # Review round 3: a whole object that holds the URL.
    "def f(row):\n    return {'meta': row.provider_meta}\n",
    "def f(row):\n    return {**row.provider_meta, 'name': row.name}\n",
    "def f(row):\n    return McpServerOut(**row.provider_meta)\n",
    "def f(row):\n    return {'meta': dict(row.provider_meta)}\n",
    "def f(server):\n    return asdict(server)\n",
    "def f(server):\n    return {'server': dataclasses.asdict(server)}\n",
    "def f(server):\n    return server.model_dump()\n",
    "def f(server):\n    return server\n",
    "def f(server):\n    return [server]\n",
    "def f(servers):\n    return servers[0]\n",
    "def f(server):\n    return {'server': server.model_dump()}\n",
    "def f(row):\n    return provider_meta\n",
    "def f(row):\n    return {'meta': row.provider_meta or {}}\n",
    "def f(row):\n    return dict(meta=row.provider_meta)\n",
    # Review round 4: a copy or a dump in a comprehension, and two more copies.
    "def f(servers):\n    return {'servers': [asdict(s) for s in servers]}\n",
    "def f(servers):\n    return [s.model_dump() for s in servers]\n",
    "def f(servers):\n    return [x.dict() for x in servers]\n",
    "def f(org):\n    return {s.name: vars(s) for s in org.servers}\n",
    "def f(servers):\n    return {'all': (asdict(x) for x in servers)}\n",
    "def f(servers):\n    return {'all': {x.__dict__ for x in servers}}\n",
    "def f(server):\n    return jsonable_encoder(server)\n",
    "def f(server):\n    return server.__dict__\n",
    "def f(stored):\n    return {'server': stored.model_dump()}\n",
    "def f(self):\n    return asdict(self.mcp_server)\n",
    # Review round 5: ``dataclasses.replace`` and ``model_validate`` copy a
    # whole server.
    "def f(server):\n    return {'server': replace(server, headers={})}\n",
    "def f(server):\n    return {'server': dataclasses.replace(server)}\n",
    "def f(server):\n    return Model.model_validate(server)\n",
    "def f(server):\n    return model_validate(server)\n",
])
def test_the_detector_finds_a_raw_read(source: str) -> None:
    assert raw_reads(source), source


@pytest.mark.parametrize("source", [
    "def f(server):\n    return {'url': mask_server_url(server.url)}\n",
    "def f(server):\n    return {'url': url_mask.mask_server_url(server.url)}\n",
    "def f(server):\n    return {'host': _host_only(server.url)}\n",
    "async def f(server):\n    return await probe(server.url)\n",
    "def f(row):\n    return {'url': row.url}\n",
    "def f(server):\n    url = mask_server_url(server.url)\n    return {'url': url}\n",
    "def f(server):\n    return bool(server.url)\n",
    "def f(row):\n    return {'title': row.provider_meta.get('label')}\n",
    "def run_stored_mcp_test(srv):\n    return {'url': srv.url}\n",
    "def f(server):\n    check = lambda row: row.provider_meta.get('url') == server.url\n"
    "    return {'ok': check}\n",
    "def f(server):\n    return {'url': mask_server_url(server.url).strip()}\n",
    "def f(server):\n    return {'https': server.url.startswith('https://')}\n",
    "def f(row):\n    return {'title': row.provider_meta['label']}\n",
    "def f(row):\n    return {'title': row.provider_meta.get('label', '').strip()}\n",
    "def f(server):\n    raise HTTPException(502, detail=mask_server_url(server.url))\n",
    "def f(server):\n    raise HTTPException(404, detail=f'no server {server.name}')\n",
    "def f(servers):\n    return {'servers': [mcp_out(s) for s in servers]}\n",
    "def f(server):\n    return mcp_out(server)\n",
    # The whole-object limits that the module text names.
    "def _server(org):\n    server = find(org)\n    return server\n",
    "def f(server: str):\n    return {'name': server}\n",
    "def f(done):\n    return {'server': done.server}\n",
    "def f(stored):\n    return stored\n",
    "def f(cred):\n    return replace(cred, provider_meta={**dict(cred.provider_meta), 'a': 1})\n",
    "def f(cred):\n    meta = {**dict(cred.provider_meta), 'a': 1}\n"
    "    return replace(cred, provider_meta=meta)\n",
    # Review round 4: ``self.stored`` holds a stored tool call (routes/agent.py).
    "def f(self):\n    return {'stored': dict(self.stored)}\n",
    "def f(servers):\n    return [s.name for s in servers]\n",
    "def f(rows):\n    return [asdict(x) for x in rows]\n",
])
def test_the_detector_allows_a_masked_or_run_read(source: str) -> None:
    assert raw_reads(source) == [], source
