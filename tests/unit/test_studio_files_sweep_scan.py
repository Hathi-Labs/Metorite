"""STU-FILE Q9: only the daily sweep deletes an object of Studio (task 5773).

The scan of the gateway source lives here and not in
``test_studio_files_sweep_r8.py``. A test that walks a folder is a scanner for
``scripts/affected_tests.py``, and the R8 files must stay below 100 scanners
(``test_affected_tests.py::test_the_sql_glob_files_of_the_real_tree_are_no_longer_scanners``).
This file needs no database.
"""

from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"


# ── i. One module deletes an object ────────────────────────────────────────


def _deletes_an_object(source: str) -> bool:
    """True when *source* calls ``object_store.delete``, or imports ``delete``
    or the module under another name."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "acb_common.object_store":
            if any(a.name in ("delete", "_sync_delete") for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom) and node.module == "acb_common":
            if any(a.name == "object_store" and a.asname for a in node.names):
                return True
        elif isinstance(node, ast.Attribute) and node.attr == "delete" \
                and ast.unparse(node.value).endswith("object_store"):
            return True
    return False


def test_the_delete_scan_sees_each_form() -> None:
    for src in ("await object_store.delete(key)", "files.object_store.delete(key)",
                "from acb_common.object_store import delete",
                "from acb_common import object_store as s"):
        assert _deletes_an_object(f"async def f():\n    {src}"), src
    assert not _deletes_an_object("from acb_common import object_store\nobject_store.enabled()")


def test_only_the_sweep_deletes_an_object_of_studio() -> None:
    """STU-FILE Q9. The bytes leave in one place only. A delete in a route or a
    write would miss each cascade, and a rollback after it would leave a row
    with no bytes. Mutation: delete an object in ``routes/studio/files.py``,
    and this goes red."""
    hits = sorted(p.relative_to(_GATEWAY).as_posix()
                  for top in ("studio", "routes/studio") for p in (_GATEWAY / top).rglob("*.py")
                  if _deletes_an_object(p.read_text(encoding="utf-8")))
    assert hits == ["studio/files_sweep.py"], hits
