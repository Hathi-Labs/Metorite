"""CRX 6d (task 6114): the code scan of the Recycle bin.

It is its own file, so a Python change does not select the R8 file beside it.
"""
from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]


def test_one_module_names_the_table() -> None:
    """No other code of the gateway, a package or an agent reads the bin."""
    found = {f.relative_to(_ROOT).as_posix() for base in ("apps", "packages")
             for f in (_ROOT / base).rglob("*.py")
             if not {".venv", "node_modules"} & set(f.parts)
             and "crm_deleted_records" in f.read_text(encoding="utf-8")}
    home = "apps/services/gateway/gateway/routes/crm/"
    assert found == {home + "recycle.py", home + "core.py", home + "__init__.py"}
