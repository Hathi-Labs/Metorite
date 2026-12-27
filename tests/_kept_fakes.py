"""Take back a fake that a product module keeps after its test (task 6648).

A test replaces ``a.f``. Inside that window, module ``b`` is imported for the
first time and runs ``from a import f``. The undo puts the real ``a.f`` back,
and ``b.f`` stays the fake for the life of the process. A test in another file
then fails, or passes for the wrong reason (tasks 6491 and 6646).

At the end of each test file, when each fixture of the file is undone, this
module looks at the product modules that the file imported for the first time.
It reads the import line of a kept fake and puts the real object in its place.
For a package that copies the names of its submodules, it takes the submodule's.
A fake that it cannot take back fails the file by name. Repair that one in the
test: import the module before the patch, or undo the patch.
"""

from __future__ import annotations

import ast
import functools
import importlib
import importlib.util
import symtable
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_PRODUCT = (str(ROOT / "apps") + "/", str(ROOT / "packages") + "/")


def _made_by_a_test(value) -> str | None:
    """The module of the test code that made ``value``, or None."""
    for source in (value, type(value)):
        try:
            module = source.__module__
        except Exception:  # a lazy proxy may raise anything
            continue
        if not isinstance(module, str):
            continue
        if module == "unittest.mock" and source is not value:
            return module
        if module.startswith("tests.") or module.rpartition(".")[2].startswith("test_"):
            return module
    return None


def _is_product(name: str, module) -> bool:
    """True for a product module under its own import name.

    A test may load a private copy of a product file under another name, with
    fakes in it on purpose. No product code imports that copy.
    """
    path = (getattr(module, "__file__", None) or "").replace("\\", "/")
    if not path.startswith(tuple(p.replace("\\", "/") for p in _PRODUCT)) or "/tests/" in path:
        return False
    stem = path.removesuffix(".py").removesuffix("/__init__")
    return stem.endswith("/" + name.replace(".", "/"))


def kept_fakes(names) -> list[tuple[str, str]]:
    """(``module.attribute``, test module that made it) for each kept fake."""
    found = []
    for name in sorted(names):
        module = sys.modules.get(name)
        if module is None or not _is_product(name, module):
            continue
        for attribute, value in list(vars(module).items()):
            maker = _made_by_a_test(value)
            if maker:
                found.append((f"{name}.{attribute}", maker))
    return found


@functools.cache
def _sources(path: str) -> dict[str, tuple[int, str, str]]:
    """name -> (level, module, dotted attribute) of what a file takes by name.

    It reads ``from a import f as g`` and ``g = a.f`` outside a function or class.
    """
    found: dict[str, tuple[int, str, str]] = {}
    modules: dict[str, str] = {}
    todo = list(reversed(ast.parse(Path(path).read_bytes()).body))
    while todo:
        node = todo.pop()
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                found[alias.asname or alias.name] = (node.level, node.module or "", alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.partition(".")[0]
                modules[alias.asname or top] = alias.name if alias.asname else top
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Attribute):
            owner, _, attribute = ast.unparse(node.value).partition(".")
            for target in node.targets:
                if isinstance(target, ast.Name) and owner in modules:
                    found[target.id] = (0, modules[owner], attribute)
        elif not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            todo.extend(reversed([n for n in ast.iter_child_nodes(node) if isinstance(n, ast.stmt)]))
    return found


def _load(name: str):
    return sys.modules.get(name) or importlib.import_module(name)


def _from_the_import_line(module, attribute: str):
    """The object that the import line of ``attribute`` names now, or None."""
    try:
        level, source, path = _sources(module.__file__)[attribute]
        if level:
            source = importlib.util.resolve_name("." * level + source, module.__package__)
        owner = _load(source)
        try:
            return functools.reduce(getattr, path.split("."), owner)
        except AttributeError:
            return _load(f"{source}.{path}")
    except Exception:  # no import line, or an import that fails: the fake stays
        return None


def _from_a_submodule(module, attribute: str):
    """The object in the submodules of a package that copies their names, or None.

    A name that the package file binds itself is no copy. A submodule may use
    the same name for another object, and that one must not take its place.
    """
    if not hasattr(module, "__path__") or f"{module.__name__}.{attribute}" in sys.modules:
        return None
    table = symtable.symtable(Path(module.__file__).read_bytes(), module.__file__, "exec")
    if attribute in table.get_identifiers():
        symbol = table.lookup(attribute)
        if symbol.is_assigned() or symbol.is_imported():
            return None
    values = {
        id(value): value
        for name, child in list(sys.modules.items())
        if name.startswith(module.__name__ + ".")
        and (value := getattr(child, "__dict__", {}).get(attribute)) is not None
    }
    return next(iter(values.values())) if len(values) == 1 else None


def _put_the_real_one_back(name: str, attribute: str) -> bool:
    """True when ``name.attribute`` is a real object again."""
    module = sys.modules[name]
    for find in (_from_the_import_line, _from_a_submodule):
        real = find(module, attribute)
        if real is not None and not _made_by_a_test(real):
            setattr(module, attribute, real)
            return True
    return False


class KeptFakes:
    """Remember who imported each new module, and judge them at the end of a file.

    A finding stays until a test of another file runs. CI runs a failed test a
    second time (``--reruns 1``), and the second try must fail too.
    """

    def __init__(self) -> None:
        self._known = set(sys.modules)
        self._new: dict[str, str] = {}
        self._file: str | None = None

    def after_test(self, nodeid: str) -> None:
        file = nodeid.partition("::")[0]
        if file != self._file:
            self._file, self._new = file, {}
        if len(sys.modules) == len(self._known):
            return
        now = set(sys.modules)
        for name in now - self._known:
            self._new.setdefault(name, nodeid)
        self._known = now

    def end_of_file(self) -> list[str]:
        """Take back each kept fake, and name each one that has to stay."""
        kept = kept_fakes(self._new)
        while True:
            # A module may take the name from another module that kept the fake.
            left = [
                (where, maker)
                for where, maker in kept
                if not _put_the_real_one_back(*where.rsplit(".", 1))
            ]
            if len(left) == len(kept):
                break
            kept = left
        return [
            f"{where} is a fake of {maker}. First import: {self._new[where.rpartition('.')[0]]}"
            for where, maker in kept
        ]
