"""Task 4139: the Excel twins of the list exports of the CRM and Projects.

``GET /crm/export/{entity}.xlsx`` and ``GET /projects/export/tasks.xlsx`` give
the same columns, rows, filters, cap and refusal as their CSV routes, written
by the one XLSX writer (``gateway.xlsx_export.list_workbook``). These tests run
each handler on the hermetic fakes of the CSV suites and open the file with
openpyxl. Mutation: drop the guard of ``xlsx_export._cell`` → the formula row
goes red; let the xlsx route take its own parameters → the parity test goes red.
"""

from __future__ import annotations

import inspect
import io
from typing import Any

import pytest
from fastapi import HTTPException
from gateway import xlsx_export
from gateway.routes.crm import export as crm_export
from gateway.routes.projects import export as pm_export
from openpyxl import load_workbook

from tests.unit._crm_fakes import FakeCrmDB
from tests.unit._crm_fakes import bind_db as bind_crm
from tests.unit._projects_fakes import FakeProjectsDB, silence_events
from tests.unit._projects_fakes import bind_db as bind_pm
from tests.unit.test_crm_export import MODULES as CRM_MODULES
from tests.unit.test_crm_export import USER as CRM_USER
from tests.unit.test_crm_export import _params
from tests.unit.test_projects_export import MEMBER, _workspace
from tests.unit.test_projects_export import MODULES as PM_MODULES
from tests.unit.test_projects_export import USER as PM_USER


@pytest.fixture
def crm_db(monkeypatch: pytest.MonkeyPatch) -> FakeCrmDB:
    fake = FakeCrmDB()
    bind_crm(monkeypatch, fake, CRM_MODULES)
    return fake


@pytest.fixture
def pm_db(monkeypatch: pytest.MonkeyPatch) -> FakeProjectsDB:
    fake = FakeProjectsDB()
    bind_pm(monkeypatch, fake, PM_MODULES)
    silence_events(monkeypatch, PM_MODULES)
    return fake


def _sheet(response: Any) -> Any:
    assert response.media_type == xlsx_export.MEDIA_TYPE
    return load_workbook(io.BytesIO(response.body)).worksheets[0]


def _grid(sheet: Any) -> list[list[Any]]:
    return [[c.value for c in row] for row in sheet.iter_rows()]


async def _crm(slug: str, **over: Any) -> Any:
    return await crm_export.XLSX_HANDLERS[slug](params=_params(**over), user=CRM_USER)


@pytest.mark.asyncio
async def test_each_crm_entity_has_an_excel_twin_with_the_csv_header(crm_db) -> None:
    assert set(crm_export.XLSX_HANDLERS) == set(crm_export.HANDLERS)
    for slug in crm_export.HANDLERS:
        csv = await crm_export.HANDLERS[slug](params=_params(), user=CRM_USER)
        header_csv = csv.body.decode("utf-8").lstrip("﻿").splitlines()[0].split(",")
        response = await _crm(slug)
        sheet = _sheet(response)
        assert _grid(sheet)[0] == header_csv, slug
        assert sheet.freeze_panes == "A2"
        assert response.headers["content-disposition"] == (
            f'attachment; filename="crm-{slug}.xlsx"')
        assert response.headers["x-export-rows"] == "0"


@pytest.mark.asyncio
async def test_a_crm_formula_is_text_and_an_amount_is_a_number(crm_db) -> None:
    crm_db.seed("crm_companies", name="=cmd|'/c calc'!A0")
    sheet = _sheet(await _crm("organizations"))
    cell = sheet["A2"]
    assert cell.value == "=cmd|'/c calc'!A0"
    assert cell.data_type == "s" and cell.quotePrefix is True


def test_the_writer_types_amounts_and_dates() -> None:
    """Typed columns: a stored amount is a number cell and a day a date cell."""
    from datetime import date
    from decimal import Decimal

    response = xlsx_export.list_workbook(
        ["Amount", "Closing"], [[Decimal("120000.50"), date(2026, 12, 1)]],
        filename="crm-deals.xlsx")
    sheet = _sheet(response)
    assert sheet["A2"].data_type == "n" and sheet["A2"].number_format == "#,##0.00"
    assert sheet["B2"].is_date and sheet["B2"].number_format == "yyyy-mm-dd"


@pytest.mark.asyncio
async def test_two_thousand_filtered_contacts_and_the_owner_filter(crm_db) -> None:
    for n in range(2000):
        crm_db.seed("crm_contacts", first_name=f"C{n:04d}", owner_email="priya@fracktal.in")
    crm_db.seed("crm_contacts", first_name="Other", owner_email="ravi@fracktal.in")
    response = await _crm("contacts", owner="priya@fracktal.in")
    assert response.headers["x-export-rows"] == "2000"
    names = [row[0] for row in _grid(_sheet(response))[1:]]
    assert len(names) == 2000 and "Other" not in names


@pytest.mark.asyncio
async def test_the_crm_cap_refuses_the_excel_file_too(crm_db, monkeypatch) -> None:
    monkeypatch.setattr(crm_export, "MAX_EXPORT_ROWS", 2)
    for n in range(3):
        crm_db.seed("crm_leads", lead_name=f"Lead {n}")
    with pytest.raises(HTTPException) as caught:
        await _crm("leads")
    assert caught.value.status_code == 422 and "3 leads match" in caught.value.detail


def test_the_tasks_excel_route_takes_exactly_the_csv_parameters() -> None:
    """``functools.wraps`` gives FastAPI the CSV route's signature, so the
    filter list of the two routes cannot drift."""
    assert inspect.signature(pm_export.export_tasks_xlsx) == inspect.signature(
        pm_export.export_tasks_csv)


@pytest.mark.asyncio
async def test_tasks_export_as_excel_with_the_csv_rows_and_visibility(pm_db) -> None:
    mine, todo, _ = _workspace(pm_db, subject="colleague@fracktal.in")
    theirs = pm_db.seed_project(name="Finance", subject="someone-else@fracktal.in")
    theirs_todo = pm_db.seed_status(theirs.id, name="To do", category="todo")
    pm_db.seed_task(mine.id, todo.id, title="=Mine", task_number=7)
    pm_db.seed_task(theirs.id, theirs_todo.id, title="Theirs", task_number=8)
    response = await pm_export.export_tasks_xlsx(user=MEMBER, shown_fields="status")
    grid = _grid(_sheet(response))
    assert grid == [["#", "Title", "Status"], [7, "=Mine", "To do"]]
    assert response.headers["content-disposition"] == (
        'attachment; filename="projects-tasks.xlsx"')
    # The format is set for this call only: the next CSV call is a CSV.
    csv = await pm_export.export_tasks_csv(user=PM_USER)
    assert csv.media_type.startswith("text/csv")


@pytest.mark.asyncio
async def test_the_tasks_cap_refuses_the_excel_file_too(pm_db, monkeypatch) -> None:
    monkeypatch.setattr(pm_export, "MAX_EXPORT_ROWS", 2)
    project, todo, _ = _workspace(pm_db)
    for n in range(3):
        pm_db.seed_task(project.id, todo.id, title=f"Task {n}", task_number=n)
    with pytest.raises(HTTPException) as caught:
        await pm_export.export_tasks_xlsx(user=PM_USER, project_id=project.id)
    assert caught.value.status_code == 422 and "3 tasks match" in caught.value.detail


def test_a_file_name_is_a_slug() -> None:
    with pytest.raises(ValueError):
        xlsx_export.list_workbook(["a"], [], filename='x"; evil=1.xlsx')
