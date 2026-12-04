"""No route and no skill returns the raw URL of an MCP server (task 5154, review P4).

INT-SEC-1a. An MCP server URL can hold a key, so a reader that a person sees
shows ``acb_common.url_mask.mask_server_url`` of it. This fence reads the
source of ``apps/services/gateway/gateway/routes/`` and ``packages/acb_skills/``
with ``ast``, and refuses a raw read of a server URL in a returned value or in
a response value:

* ``<server>.url``, where ``<server>`` is a name such as ``server``, ``srv``,
  ``stored`` or ``existing``, or a name that ends with ``_server``;
* ``<x>.provider_meta["url"]`` and ``<x>.provider_meta.get("url")``;
* a local name that the same function set from one of the two above.

A response value is a value of a ``dict`` literal, a keyword of ``dict(...)``,
or a keyword of a call to a name that ends with ``Out`` or ``Response``. A
read inside ``mask_server_url(...)`` is allowed. A read inside another call is
an argument, not the returned value, so the fence does not count it.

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
* ``provider_meta`` copied to another name first (``meta = row.provider_meta``);
* a raw URL in a log line, a text template or an exception message.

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
_MASK_CALL = "mask_server_url"
_RESPONSE_CALL = re.compile(r"(?:Out|Response)$")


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
        name = _call_name(expr)
        if name not in ("str", "format", "repr"):
            return False  # mask_server_url(...), or an argument of another call
    if isinstance(expr, ast.Lambda | ast.FunctionDef | ast.AsyncFunctionDef | ast.Dict):
        return False  # a dict is a sink of its own, so it is read once
    return any(_holds_raw(child, tainted) for child in ast.iter_child_nodes(expr))


def _sinks(fn: ast.AST) -> Iterator[ast.expr]:
    """The returned values and the response values of *fn*, not of a nested def."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        if isinstance(node, ast.Return) and node.value is not None:
            yield node.value
        elif isinstance(node, ast.Dict):
            yield from (v for v in node.values if v is not None)
        elif isinstance(node, ast.Call) and (
                _call_name(node) == "dict" or _RESPONSE_CALL.search(_call_name(node))):
            yield from (k.value for k in node.keywords)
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
        for sink in _sinks(scope):
            if _holds_raw(sink, tainted):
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
])
def test_the_detector_allows_a_masked_or_run_read(source: str) -> None:
    assert raw_reads(source) == [], source
