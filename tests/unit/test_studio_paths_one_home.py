"""The path and size rules of a Studio draft have one home (PUB-2a).

Spec: ``project-docs/specs/app_store.md`` §6. The gateway store and the
release ingest of the Console must read ONE rule, so
``packages/acb_common/acb_common/studio_paths.py`` holds it. The gateway
``studio/packages_store.py`` imports each moved name and defines none of them.

This fence fails when:

* a second ``def check_file_paths`` or ``def is_module_path`` appears under
  ``apps/`` or ``packages/``,
* ``packages_store.py`` defines a moved name again, or
* a moved name of the store is not the object of ``studio_paths``.

The TypeScript twin ``filePaths.ts`` is a client copy on purpose. The shared
fixtures pin it, so this scan reads Python files only.
"""

from __future__ import annotations

import ast
from pathlib import Path

from acb_common import studio_paths
from gateway.studio import packages_store as store

ROOT = Path(__file__).resolve().parents[2]
HOME = "packages/acb_common/acb_common/studio_paths.py"
STORE = "apps/services/gateway/gateway/studio/packages_store.py"
#: The functions that may have one definition only.
ONE_DEF = ("check_file_paths", "is_module_path")
#: Each name that PUB-2a moved out of the store.
MOVED = ("MAX_MANIFEST_BYTES", "MAX_FILES_BYTES", "MAX_FILE_PATH_CHARS", "MAX_FILE_PATH_DEPTH",
         "FILE_EXTENSIONS", "MODULES_DIR", "MODULE_FILES", "MODULE_NAME", "SCREENS_DIR",
         "AGENTS_FILE", "MODULE_PATH_TEXT", "WINDOWS_RESERVED", "_FILE_SEGMENT",
         "_check_path_segment", "is_module_path", "_good_module_name", "only_module_files",
         "is_source_file", "is_screen_source", "only_code_files", "check_file_paths",
         "_check_one_path")
#: The moved names that the store reads, or that its callers read as
#: ``packages_store.<name>``. The private helpers stay in ``studio_paths``.
IMPORTED = tuple(n for n in MOVED
                 if n not in ("_FILE_SEGMENT", "_check_path_segment", "_check_one_path"))
_SKIP = {"node_modules", ".venv", "__pycache__", ".git"}


def _defined(tree: ast.AST) -> set[str]:
    """Each name that *tree* binds at the top level: a def, a class or an assignment."""
    out: set[str] = set()
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            out.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
    return out


def _defs_of(source: str, names: tuple[str, ...]) -> list[str]:
    """Each ``def`` of a name in *names*, at any depth of *source*."""
    return [n.name for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name in names]


def _sites() -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {}
    for top in ("apps", "packages"):
        for path in (ROOT / top).rglob("*.py"):
            if _SKIP & set(path.parts):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if not any(f"def {n}" in text for n in ONE_DEF):
                continue
            found = _defs_of(text, ONE_DEF)
            if found:
                hits[path.relative_to(ROOT).as_posix()] = sorted(found)
    return hits


def test_each_rule_has_one_definition() -> None:
    assert _sites() == {HOME: sorted(ONE_DEF)}


def test_the_scan_finds_a_second_definition() -> None:
    """Non-vacuity: a copy of the rule in a gateway file is a hit."""
    copy = "def check_file_paths(files):\n    return None\n\n\ndef is_module_path(p):\n    pass\n"
    assert _defs_of(copy, ONE_DEF) == ["check_file_paths", "is_module_path"]


def test_the_store_defines_no_moved_name() -> None:
    tree = ast.parse((ROOT / STORE).read_text(encoding="utf-8"))
    assert _defined(tree) & set(MOVED) == set()
    home = _defined(ast.parse((ROOT / HOME).read_text(encoding="utf-8")))
    assert set(MOVED) <= home


def test_the_store_imports_each_moved_name_from_the_one_home() -> None:
    tree = ast.parse((ROOT / STORE).read_text(encoding="utf-8"))
    imported = {a.name for n in tree.body if isinstance(n, ast.ImportFrom)
                and n.module == "acb_common.studio_paths" for a in n.names}
    assert set(IMPORTED) <= imported
    for name in IMPORTED:
        assert getattr(store, name) is getattr(studio_paths, name), name
