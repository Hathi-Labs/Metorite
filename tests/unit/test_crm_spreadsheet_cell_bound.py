"""CAPS-4 (task 5431): the cell bound of the CRM module route counts only the
columns that the file writes.

A module can hold many hidden field definitions. The file shows Name, each
visible field and three record columns, so only those count. Mutation: count
every definition (``len(definitions) + 4``), and the wide hidden module is
refused, so ``test_hidden_fields_do_not_count`` turns red.
"""

from __future__ import annotations

import contextlib
from types import SimpleNamespace
from typing import Any

import pytest
from gateway import xlsx_export as xe
from gateway.routes.crm import spreadsheet as crm_sheet


def _defs(visible: int, hidden: int) -> list[Any]:
    out = [SimpleNamespace(key=f"v{i}", label=f"V{i}", visible=True, position=i, options=None)
           for i in range(visible)]
    out += [SimpleNamespace(key=f"h{i}", label=f"H{i}", visible=False, position=100 + i,
                            options=None) for i in range(hidden)]
    return out


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch):
    def install(defs: list[Any], n: int) -> None:
        rows = [{"id": str(i), "name": f"R{i}", "owner_email": "", "ext_created_at": None,
                 "ext_modified_at": None, "fields": {d.key: i for d in defs}}
                for i in range(n)]

        async def _list(**_k: Any) -> Any:
            return SimpleNamespace(near=None, rows=rows, total=n, module="Install_Base",
                                   field_defs=defs)

        @contextlib.asynccontextmanager
        async def _session():
            yield None

        async def _mirrored(_db: Any) -> dict[str, Any]:
            return {}

        monkeypatch.setattr(crm_sheet, "list_module_records", _list)
        monkeypatch.setattr(crm_sheet, "_tenant_session", _session)
        monkeypatch.setattr(crm_sheet, "mirrored_modules", _mirrored)

    return install


async def test_hidden_fields_do_not_count(module, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xe, "MAX_EXPORT_CELLS", 100)
    module(_defs(visible=2, hidden=300), 10)  # 10 rows x 6 columns = 60 cells
    table = await crm_sheet._module_table("Install_Base", {}, user=None)
    assert len(table.rows) == 10 and len(table.fields) == 6
    assert crm_sheet._written_columns(_defs(2, 300)) == len(table.fields)


async def test_visible_fields_over_the_cell_bound_are_refused(
    module, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(xe, "MAX_EXPORT_CELLS", 100)
    module(_defs(visible=20, hidden=0), 10)  # 10 x 24 = 240 cells
    with pytest.raises(xe.SpreadsheetError, match="240 cells"):
        await crm_sheet._module_table("Install_Base", {}, user=None)
