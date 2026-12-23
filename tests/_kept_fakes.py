"""Find a fake that a product module keeps after its test (task 6648, CIV-8p).

A test replaces ``a.f``. Inside that window, module ``b`` is imported for the
first time and runs ``from a import f``. The undo puts the real ``a.f`` back,
and ``b.f`` stays the fake for the life of the process. A test in another file
then fails, or passes for the wrong reason (tasks 6491 and 6646).

The check looks only at the product modules that a test imported for the first
time. It looks at the end of the file, when each fixture of the file is undone.
Repair: import module ``b`` before the patch.
"""

from __future__ import annotations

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


def _is_product(module) -> bool:
    path = (getattr(module, "__file__", None) or "").replace("\\", "/")
    return path.startswith(tuple(p.replace("\\", "/") for p in _PRODUCT)) and "/tests/" not in path


def kept_fakes(names) -> list[tuple[str, str]]:
    """(``module.attribute``, test module that made it) for each kept fake."""
    found = []
    for name in sorted(names):
        module = sys.modules.get(name)
        if module is None or not _is_product(module):
            continue
        for attribute, value in list(vars(module).items()):
            maker = _made_by_a_test(value)
            if maker:
                found.append((f"{name}.{attribute}", maker))
    return found


class KeptFakes:
    """Remember who imported each new module, and judge them at the end of a file."""

    def __init__(self) -> None:
        self._known = set(sys.modules)
        self._new: dict[str, str] = {}

    def after_test(self, nodeid: str) -> None:
        if len(sys.modules) == len(self._known):
            return
        now = set(sys.modules)
        for name in now - self._known:
            self._new.setdefault(name, nodeid)
        self._known = now

    def end_of_file(self) -> list[str]:
        new, self._new = self._new, {}
        return [
            f"{where} is a fake of {maker}. First import: {new[where.rpartition('.')[0]]}"
            for where, maker in kept_fakes(new)
        ]
