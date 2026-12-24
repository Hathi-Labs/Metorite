"""TLY-1: the fences of apps/connectors/AGENTS.md for the Tally bridge.

1. The program imports nothing from apps/services or packages/ (it ships alone).
2. The three modules stay apart: the reader imports neither the tools nor the
   transport, and the tools do not import the transport (brief section 8).
3. Brief test 17: no company name, domain or ledger name of ours in the
   program or its defaults.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
PKG = ROOT / "tally_bridge"

# Every top-level package of the monorepo that a shipped program must not import.
_MONOREPO = {p.name for p in (REPO / "packages").iterdir() if p.is_dir()}
for kind in ("services", "agents", "skills"):
    for p in (REPO / "apps" / kind).iterdir():
        if p.is_dir():
            _MONOREPO.add(p.name.replace("-", "_"))
            for child in p.iterdir():
                if (child / "__init__.py").is_file():
                    _MONOREPO.add(child.name)

# Names and domains of ours (brief test 17). Lowercase.
_OURS = re.compile(r"hathi|metorite\.com", re.I)


# Folders that a local run makes and git ignores. They are not the program.
_LOCAL_ONLY = {"__pycache__", ".venv", "build", "dist", ".pytest_cache", ".ruff_cache"}


def _py_files(under: Path) -> list[Path]:
    return sorted(under.rglob("*.py"))


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def test_the_program_has_the_three_modules():
    for name in ("reader", "tools", "transport"):
        assert (PKG / name / "__init__.py").is_file(), name


def test_the_program_imports_nothing_of_the_monorepo():
    assert "gateway" in _MONOREPO and "acb_common" in _MONOREPO
    bad = []
    for f in _py_files(PKG):
        for mod in _imports(f):
            if mod.split(".")[0] in _MONOREPO:
                bad.append(f"{f.relative_to(REPO)} imports {mod}")
    assert not bad, bad


def _module_imports(module: str) -> set[str]:
    out: set[str] = set()
    for f in _py_files(PKG / module):
        out |= {m for m in _imports(f) if m.startswith("tally_bridge.")}
    return out


def test_the_reader_imports_neither_the_tools_nor_the_transport():
    bad = {
        m
        for m in _module_imports("reader")
        if m.startswith(("tally_bridge.tools", "tally_bridge.transport"))
    }
    assert not bad, bad


def test_the_reader_and_the_tools_do_not_import_the_setup_page():
    bad = {
        m
        for module in ("reader", "tools")
        for m in _module_imports(module)
        if m.startswith("tally_bridge.setup")
    }
    assert not bad, bad


def test_the_local_copy_imports_only_the_reader():
    """TLY-4. The copy reads Tally through the reader. It never imports the
    tools, the transport or the setup page, so the tools can import it."""
    bad = {
        m
        for m in _module_imports("localcopy")
        if m.startswith(("tally_bridge.tools", "tally_bridge.transport", "tally_bridge.setup"))
    }
    assert not bad, bad


def test_the_windows_module_imports_no_reader_tools_transport_or_setup():
    """TLY-5. The Windows side sits behind the store and key seams. It never
    reaches into the reader, the tools, the transport or the setup page."""
    bad = {
        m
        for m in _module_imports("windows")
        if m.startswith(("tally_bridge.reader", "tally_bridge.tools",
                         "tally_bridge.transport", "tally_bridge.setup"))
    }
    assert not bad, bad


def test_no_module_but_the_entry_point_imports_the_windows_side():
    bad = {
        f"{module}: {m}"
        for module in ("reader", "tools", "transport", "setup", "localcopy")
        for m in _module_imports(module)
        if m.startswith("tally_bridge.windows")
    }
    assert not bad, bad


def test_the_reader_does_not_import_the_local_copy():
    bad = {m for m in _module_imports("reader") if m.startswith("tally_bridge.localcopy")}
    assert not bad, bad


def test_the_tools_do_not_import_the_transport():
    bad = {m for m in _module_imports("tools") if m.startswith("tally_bridge.transport")}
    assert not bad, bad


def test_no_name_of_ours_in_the_program():
    """Brief test 17, over every file of the program folder."""
    hits = []
    for f in sorted(ROOT.rglob("*")):
        if not f.is_file() or _LOCAL_ONLY.intersection(f.relative_to(ROOT).parts):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            if _OURS.search(line):
                hits.append(f"{f.relative_to(REPO)}:{n}")
    assert not hits, hits


def test_the_program_is_not_a_workspace_member():
    import tomllib

    root = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    members = root["tool"]["uv"]["workspace"]["members"]
    assert not any(m.startswith("apps/connectors") for m in members)


# --- BC-OP-2: the rules of BC-D7 (integrations_console.md §3.8.15.1) ----------


def test_the_bc_reader_imports_only_the_settings():
    """BC-D7: ``bc/reader/`` imports only ``settings`` and its own modules."""
    bad = {
        m
        for m in _module_imports("bc/reader")
        if m != "tally_bridge.settings" and not m.startswith("tally_bridge.bc.reader")
    }
    assert not bad, bad


def test_the_bc_package_imports_no_tally_reader_tools_setup_or_windows_side():
    """BC-D7: no BC module imports the Tally reader, the tools, the setup page,
    the local copy or the Windows side. The BC credential stores reuse the
    ``Blob`` of the link store, and nothing else of the transport."""
    bad = {
        m
        for m in _module_imports("bc")
        if (
            m.startswith((
                "tally_bridge.reader", "tally_bridge.tools", "tally_bridge.setup",
                "tally_bridge.localcopy", "tally_bridge.windows",
            ))
            # BC-D8: the BC tools may import the kind-neutral helpers.
            and m != "tally_bridge.tools.base"
        )
        or (m.startswith("tally_bridge.transport") and m != "tally_bridge.transport.link.store")
    }
    assert not bad, bad


def test_the_bc_reader_does_not_import_the_bc_credentials():
    bad = {m for m in _module_imports("bc/reader") if m == "tally_bridge.bc.credentials"}
    assert not bad, bad


def test_each_bc_fixture_that_we_wrote_is_synthetic():
    """apps/connectors/AGENTS.md rule 5. The recorder of BC-OP-5 writes to
    ``fixtures/bc/recorded/``, and those files are not hand-written."""
    folder = ROOT / "fixtures" / "bc"
    names = [
        f.name for f in folder.iterdir()
        if f.is_file() and f.suffix == ".json" and "SYNTHETIC" not in f.name
    ]
    assert not names, names


def test_the_settings_import_nothing_of_bc():
    """The settings sit under the BC reader. ``bc/reader/tls.py`` imports
    ``normal_pin`` from the settings, never the other way, so no import cycle
    can form when a reader module imports the settings."""
    bad = {m for m in _imports(PKG / "settings.py") if m.startswith("tally_bridge.bc")}
    assert not bad, bad


# --- BC-OP-3: the rules of BC-D8 (integrations_console.md §3.8.15.1) ----------

#: The names that only ``tools/base.py`` defines. A copy in ``bc/tools/`` is a
#: second seam.
_BASE_ONLY = frozenset({"pick_company", "day_range", "CALL_CODE"})
#: What ``bc/tools/`` may import of the program (BC-D7).
_BC_TOOLS_MAY_IMPORT = ("tally_bridge.bc.reader", "tally_bridge.bc.tools")
_BC_TOOLS_MAY_IMPORT_EXACT = frozenset({"tally_bridge.settings", "tally_bridge.tools.base"})


def _defined_names(source: str) -> set[str]:
    """Each name that a module binds: a function, a class, an assignment
    target, a ``for`` or ``with`` target, or an import alias that renames."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            for a in node.names:
                if a.asname and a.asname != a.name:
                    names.add(a.asname)
    return names


def _base_only_defined(source: str) -> set[str]:
    return _defined_names(source) & _BASE_ONLY


def _base_reader_imports(source: str) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level > 0:
            # A relative import hides what it reaches, so base.py has none.
            dots = "." * node.level
            out.add(f"relative import {dots}{node.module or ''}")
            continue
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
        else:
            continue
        out |= {
            m for m in mods
            if m.startswith(("tally_bridge.reader", "tally_bridge.bc", "tally_bridge.localcopy"))
        }
    return out


def test_bc_tools_define_no_pick_company_day_range_or_call_code():
    """BC-D8: ``bc/tools/`` uses the helpers of ``tools/base.py``. It never
    defines its own ``pick_company``, ``day_range`` or ``CALL_CODE``."""
    files = _py_files(PKG / "bc" / "tools")
    assert files, "bc/tools/ is missing"
    bad = {
        f"{f.relative_to(REPO)}: {n}"
        for f in files
        for n in _base_only_defined(f.read_text(encoding="utf-8"))
    }
    assert not bad, bad


def test_tools_base_imports_no_reader():
    """BC-D8: ``tools/base.py`` is kind-neutral. It imports no reader of any kind."""
    bad = _base_reader_imports((PKG / "tools" / "base.py").read_text(encoding="utf-8"))
    assert not bad, bad


def test_bc_tools_import_only_the_bc_reader_the_settings_and_tools_base():
    """BC-D7: ``bc/tools/`` imports ``bc/reader/``, ``settings`` and
    ``tools/base.py``. It never imports ``tools/common.py``, the Tally reader,
    the transport or the setup page."""
    bad = {
        m
        for m in _module_imports("bc/tools")
        if m not in _BC_TOOLS_MAY_IMPORT_EXACT and not m.startswith(_BC_TOOLS_MAY_IMPORT)
    }
    assert not bad, bad


def test_the_tally_helpers_are_one_seam():
    """BC-D8: ``tools/common.py`` re-exports the moved names, so they are the
    same objects as in ``tools/base.py``. It defines none of them again."""
    import sys

    sys.path.insert(0, str(ROOT))
    from tally_bridge.tools import base, common, server

    for name in (
        "READ_ONLY", "NONE_ALLOWED", "MAX_ANSWER_BYTES", "TOO_LARGE", "TEXT_LIMIT", "Refusal",
        "day", "day_range", "short", "iso", "answer", "refuse", "pick_company", "CALL_CODE",
    ):
        assert getattr(common, name) is getattr(base, name), name
    assert server._BridgeMCP is base.BridgeMCP
    assert server._compact_schemas is base.compact_schemas
    common_src = (PKG / "tools" / "common.py").read_text(encoding="utf-8")
    assert not _base_only_defined(common_src), _base_only_defined(common_src)


def test_none_allowed_does_not_name_tally():
    import sys

    sys.path.insert(0, str(ROOT))
    from tally_bridge.tools.base import NONE_ALLOWED

    assert "tally" not in NONE_ALLOWED.lower()


@pytest.mark.parametrize(
    "source",
    [
        "def pick_company(settings, company):\n    return company\n",
        "async def day_range(a, b, c):\n    return a, b\n",
        "from contextvars import ContextVar\nCALL_CODE = ContextVar('x')\n",
        "CALL_CODE: object = None\n",
        "from tally_bridge.tools.common import pick_company as pick_company\n"
        "from tally_bridge.tools.base import guarded as day_range\n",
        "class CALL_CODE:\n    pass\n",
    ],
)
def test_the_bc_d8_fence_fails_on_a_copy_in_bc_tools(source):
    """The fence finds each form of a copy of a base-only name."""
    assert _base_only_defined(source)


def test_the_bc_d8_fence_passes_an_import_of_the_base_names():
    source = (
        "from tally_bridge.tools.base import CALL_CODE, day_range, pick_company\n"
        "x = pick_company(s, None)\n"
    )
    assert not _base_only_defined(source)


@pytest.mark.parametrize(
    "source",
    [
        "from tally_bridge.reader import TallyDown\n",
        "import tally_bridge.reader.client\n",
        "from tally_bridge.bc.reader import BcError\n",
        "from tally_bridge import reader\n",
        "from tally_bridge.localcopy.store import CopyStore\n",
        "from ..reader import X\n",
        "from . import common\n",
        "from .base import answer\n",
    ],
)
def test_the_bc_d8_fence_fails_when_base_imports_a_reader(source):
    assert _base_reader_imports(source)

# --- CONN-2: the plug-in seam (integrations_console.md §3.8.16.5) -------------


def _full_imports(path: Path) -> set[str]:
    """Each module that *path* imports, with ``from a import b`` read as both
    ``a`` and ``a.b``, so ``from tally_bridge import bc`` counts as the bc
    package. A relative import counts as ``.<module>``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            names.add(base)
            names |= {f"{base}.{a.name}".replace("..", ".") for a in node.names}
    return names


def _is_kind(node: ast.AST) -> bool:
    return (isinstance(node, ast.Attribute) and node.attr == "kind") or (
        isinstance(node, ast.Name) and node.id == "kind"
    )


def _is_text(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str)
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return any(_is_text(e) for e in node.elts)
    return False


def _is_kind_read(node: ast.AST) -> bool:
    """``kind``, ``<x>.kind`` or ``getattr(<x>, "kind")``."""
    if _is_kind(node):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) >= 2
        and isinstance(node.args[1], ast.Constant)
        and node.args[1].value == "kind"
    )


def _kind_compares(path: Path) -> list[int]:
    """The lines where a Compare has a read of the kind on one side and a text
    value on another, and each ``match`` on a read of the kind."""
    hits = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            if any(_is_kind_read(s) for s in sides) and any(_is_text(s) for s in sides):
                hits.append(node.lineno)
        elif isinstance(node, ast.Match) and _is_kind_read(node.subject):
            hits.append(node.lineno)
    return hits


#: The two files of CONN-D2 that read the plug-in of ``settings.kind``.
_KIND_SITES = ("__main__.py", "linkcli.py")
#: ``linkcli.bc_store`` (BC-OP-2) builds the store of the BC credential. A
#: credential store is not a part of a plug-in, and CONN-3a adds its
#: ``--macos`` branch there (§3.8.16.1 CONN-D5). Every other bc module is out.
#: Write it as ``from tally_bridge.bc.credentials import ...``.
_BC_ALLOWED = "tally_bridge.bc.credentials"


def test_the_entry_point_and_linkcli_do_not_compare_the_kind_to_a_text():
    """CONN-D2: no ``if`` on the kind at a site. The plug-in record answers."""
    hits = {name: _kind_compares(PKG / name) for name in _KIND_SITES}
    assert not any(hits.values()), hits


def test_the_entry_point_imports_the_plugins_and_no_bc_module():
    assert any(m.startswith("tally_bridge.plugins") for m in _full_imports(PKG / "__main__.py"))
    bad = {
        f"{name}: {m}"
        for name in _KIND_SITES
        for m in _full_imports(PKG / name)
        if (m == "tally_bridge.bc" or m.startswith("tally_bridge.bc."))
        and not (m == _BC_ALLOWED or m.startswith(_BC_ALLOWED + "."))
    }
    assert not bad, bad


def test_the_catalog_imports_nothing_of_the_program():
    """CONN-D3: ``settings.py`` imports the catalog, so the catalog imports
    nothing of the program, and no import cycle can form."""
    bad = {
        m for m in _full_imports(PKG / "plugins" / "catalog.py")
        if m.startswith((".", "tally_bridge"))
    }
    assert not bad, bad


def test_the_settings_and_the_readers_import_no_factories_and_no_tools():
    """CONN-D3: the factories import the readers and the tools, so neither
    imports the factories, and the settings and the readers import no tools."""
    files = [PKG / "settings.py", *_py_files(PKG / "reader"), *_py_files(PKG / "bc" / "reader")]
    bad = {
        f"{f.relative_to(PKG)}: {m}"
        for f in files
        for m in _full_imports(f)
        if m.startswith("tally_bridge.plugins.factories")
        or ".tools" in m
        or m.startswith("tally_bridge.tools")
    }
    assert not bad, bad


def test_the_plugins_import_no_transport_and_no_setup_page():
    bad = {
        f"{f.relative_to(PKG)}: {m}"
        for f in _py_files(PKG / "plugins")
        for m in _full_imports(f)
        if m.startswith(("tally_bridge.transport", "tally_bridge.setup"))
    }
    assert not bad, bad


def test_only_the_entry_point_imports_the_factories():
    """CONN-D2: the factories load a reader and tools. Only ``__main__.py``
    imports them."""
    bad = {
        str(f.relative_to(PKG))
        for f in _py_files(PKG)
        if f.name != "__main__.py" and f.parent != PKG / "plugins"
        and any(m.startswith("tally_bridge.plugins.factories") for m in _full_imports(f))
    }
    assert not bad, bad


def test_the_factories_import_no_reader_tools_or_bc_at_the_top_level():
    """CONN-D2: each factory imports its reader and its tools inside its body,
    so an import of ``factories`` loads none of them."""
    tree = ast.parse((PKG / "plugins" / "factories.py").read_text(encoding="utf-8"))
    top: set[str] = set()
    todo: list[ast.AST] = list(tree.body)
    while todo:  # each statement that runs at import: not a function body
        node = todo.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        todo.extend(ast.iter_child_nodes(node))
        if isinstance(node, ast.Import):
            top |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = ("." * node.level) + (node.module or "")
            top |= {base, *(f"{base}.{a.name}" for a in node.names)}
    bad = {
        m for m in top
        if m.startswith(("tally_bridge.reader", "tally_bridge.tools", "tally_bridge.bc", "."))
    }
    assert not bad, bad


# --- BC-OP-4b: the BC routes of the setup page (BC-D7, §3.8.15.1) ------------------

#: What ``setup/bc_routes.py`` may not import. It reads BC through the BC
#: reader, says each error with the sentences of ``bc/tools/guard.py``, and
#: takes the credential store from its caller.
_BC_ROUTES_REFUSED = (
    "tally_bridge.transport",  # the store comes in from the entry point
    "tally_bridge.reader",  # the Tally reader
    "tally_bridge.tools.common",  # the Tally map of the tools
    "tally_bridge.windows",
    "tally_bridge.macos",
    "tally_bridge.plugins.factories",  # only the entry point imports them
    "tally_bridge.linkcli",
)


def _bc_routes_refused(path: Path) -> set[str]:
    return {
        m for m in _full_imports(path)
        if any(m == r or m.startswith(r + ".") for r in _BC_ROUTES_REFUSED)
    }


def test_the_bc_setup_routes_import_no_transport_tally_reader_or_factories():
    path = PKG / "setup" / "bc_routes.py"
    assert path.is_file(), "setup/bc_routes.py is missing (BC-D7)"
    bad = _bc_routes_refused(path)
    assert not bad, bad


def test_only_the_setup_page_imports_the_bc_setup_routes():
    """BC-D7: the BC routes are a part of the setup page. The reader, the
    tools and the transport never import them."""
    bad = {
        str(f.relative_to(PKG))
        for f in _py_files(PKG)
        if f.parent != PKG / "setup"
        and any(m.startswith("tally_bridge.setup.bc_routes") for m in _full_imports(f))
    }
    assert not bad, bad


@pytest.mark.parametrize(
    "source",
    [
        "from tally_bridge.reader import TallyClient\n",
        "from tally_bridge.transport.link.store import Blob\n",
        "import tally_bridge.plugins.factories\n",
        "from tally_bridge.tools import common\n",
    ],
)
def test_the_bc_routes_fence_fails_on_a_refused_import(tmp_path, source):
    path = tmp_path / "bc_routes.py"
    path.write_text(source, encoding="utf-8")
    assert _bc_routes_refused(path)
