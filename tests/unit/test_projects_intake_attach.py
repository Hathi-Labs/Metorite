"""WS-SF SF-4 (task 4310) — attach a report to a known bug, and undo it.

Spec: ``project-docs/specs/software_factory.md`` §3.4.

Hermetic, as ``test_projects_intake.py``: route functions called directly
against ``_projects_fakes.FakeProjectsDB``. The real SQL runs in
``test_projects_intake_attach_r8.py`` (R8).

The direction of a report link: ``source_task_id`` is the intake item,
``target_task_id`` is the known bug. The count is 1 + those links.
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from gateway.routes.projects import intake as pm_intake

from tests.unit._projects_fakes import (
    FakeProjectsDB,
    bind_db,
    member_user,
    page,
    silence_events,
)
from tests.unit.test_projects_intake import (
    MODULES,
    USER,
    _captured,
    _triage,
    _workspace,
)


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> FakeProjectsDB:
    fake = FakeProjectsDB()
    bind_db(monkeypatch, fake, MODULES)
    return fake


@pytest.fixture
def events(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    return silence_events(monkeypatch, MODULES)

SECRET_TITLE = "Payroll export leaks salaries of the board"
SECRET_TEXT = "Steps: open the private payroll sheet"


def _links(db) -> list[dict]:
    return [r for r in db.rows("pm_task_links") if r["link_type"] == "duplicates"]


def _bug_activities(db, bug) -> list[dict]:
    return [a for a in db.activities("system") if str(a.get("task_id")) == str(bug.id)]


def _world(db):
    project, todo = _workspace(db)
    triage = _triage(db, project)
    bug = db.seed_task(project.id, todo.id, title="Known bug")
    return project, todo, triage, bug


async def _attach(item, bug, *, user=USER, attach=True):
    return await pm_intake.duplicate_intake(
        str(item.id),
        pm_intake.DuplicateIn(duplicate_of_task_id=str(bug.id), attach=attach),
        user=user,
    )


async def test_without_attach_the_duplicate_ruling_is_unchanged(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage, title="Same again")

    result = await _attach(item, bug, attach=False)

    assert _links(db) == []
    assert "report_count" not in result and "link_id" not in result
    assert result["intake"]["status"] == "duplicate"
    assert _bug_activities(db, bug) == []
    assert ("pm.intake.duplicate", {
        "task_id": str(item.id), "duplicate_of_task_id": str(bug.id),
    }) in events


async def test_the_body_field_is_opt_in() -> None:
    assert pm_intake.DuplicateIn(duplicate_of_task_id="x").attach is False


async def test_attach_writes_the_link_the_activity_and_the_count(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage, title="Same again")

    result = await _attach(item, bug)

    (link,) = _links(db)
    # THE DIRECTION: the intake item duplicates the known bug.
    assert str(link["source_task_id"]) == str(item.id)
    assert str(link["target_task_id"]) == str(bug.id)
    assert result["report_count"] == 2
    assert result["link_id"] == str(link["id"])
    assert result["intake"]["status"] == "duplicate"
    assert result["task"]["archived_at"] is not None
    (reported,) = [
        a for a in _bug_activities(db, bug) if a["meta"].get("intake") == "attached"
    ]
    assert reported["body"] == pm_intake.REPORTED_AGAIN_BODY
    assert reported["meta"]["duplicate_task_id"] == str(item.id)
    assert reported["meta"]["reporter"] == "owner@fracktal.in"
    assert reported["meta"]["report_count"] == 2
    assert ("pm.intake.duplicate", {
        "task_id": str(item.id), "duplicate_of_task_id": str(bug.id), "attached": True,
    }) in events
    # One commit: the ruling and the attach are one transaction.
    assert db.committed == 1


async def test_a_second_attach_raises_the_count_to_three(db, events) -> None:
    project, _, triage, bug = _world(db)
    first = _captured(db, project, triage, title="Once")
    second = _captured(db, project, triage, title="Twice")

    assert (await _attach(first, bug))["report_count"] == 2
    assert (await _attach(second, bug))["report_count"] == 3
    assert await pm_intake.report_count(db, str(bug.id)) == 3


async def test_the_count_reads_only_links_that_point_at_the_bug(db, events) -> None:
    """The direction is tested: a link FROM the bug adds nothing."""
    project, todo, _, bug = _world(db)
    other = db.seed_task(project.id, todo.id, title="Other")
    db.seed("pm_task_links", source_task_id=bug.id, target_task_id=other.id,
            link_type="duplicates")
    db.seed("pm_task_links", source_task_id=other.id, target_task_id=bug.id,
            link_type="relates_to")
    assert await pm_intake.report_count(db, str(bug.id)) == 1
    assert await pm_intake.report_count(db, str(other.id)) == 2


async def test_an_outside_capture_names_its_channel(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = db.seed_task(project.id, triage.id, title="From mail")
    db.seed("pm_intake", task_id=item.id, status="pending",
            created_by="owner@fracktal.in", source="email", source_ref="ann@client.test")

    await _attach(item, bug)

    (reported,) = [
        a for a in _bug_activities(db, bug) if a["meta"].get("intake") == "attached"
    ]
    assert reported["meta"]["reporter_source"] == "email"
    assert reported["meta"]["reporter_ref"] == "ann@client.test"
    assert reported["meta"]["reporter_label"] == "email · ann@client.test"


async def test_the_bug_activity_carries_no_intake_text(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage, title=SECRET_TITLE, description=SECRET_TEXT)

    await _attach(item, bug)

    for activity in _bug_activities(db, bug):
        dumped = repr(activity.get("body")) + repr(activity.get("meta"))
        assert SECRET_TITLE not in dumped
        assert SECRET_TEXT not in dumped


async def test_a_target_the_caller_cannot_see_is_404(db, events) -> None:
    member = member_user("colleague@fracktal.in")
    mine = db.seed_project(name="Mine", subject="colleague@fracktal.in")
    triage = _triage(db, mine)
    item = _captured(db, mine, triage)
    hidden = db.seed_project(name="Hidden", subject=None)
    theirs = db.seed_status(hidden.id, name="To do", category="todo")
    bug = db.seed_task(hidden.id, theirs.id, title="Unseen")

    with pytest.raises(HTTPException) as exc:
        await _attach(item, bug, user=member)
    assert exc.value.status_code == 404
    assert _links(db) == []
    assert db.rows("pm_intake")[0]["status"] == "pending"


async def test_undo_removes_the_link_and_restores_the_item(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage, title="Same again")
    await _attach(item, bug)

    result = await pm_intake.undo_duplicate_intake(str(item.id), user=USER)

    assert _links(db) == []
    assert result["link_removed"] is True
    assert result["intake"]["status"] == "pending"
    assert result["intake"]["duplicate_of_task_id"] is None
    assert result["task"]["archived_at"] is None
    assert await pm_intake.report_count(db, str(bug.id)) == 1
    queue = await pm_intake.list_intake(user=USER, page=page())
    assert [str(r["id"]) for r in queue["rows"]] == [str(item.id)]
    assert any(
        a["meta"].get("intake") == "restored" and a["meta"]["link_removed"] is True
        for a in db.activities("system")
    )
    # The one link remover writes a `link` activity on each end.
    removed = [a for a in db.activities("link")
               if a["meta"].get("link_action") == "removed"]
    assert {str(a["task_id"]) for a in removed} == {str(item.id), str(bug.id)}
    assert ("pm.intake.restored", {
        "task_id": str(item.id), "duplicate_of_task_id": str(bug.id),
    }) in events


async def test_undo_of_a_plain_duplicate_restores_with_no_link(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage)
    await _attach(item, bug, attach=False)

    result = await pm_intake.undo_duplicate_intake(str(item.id), user=USER)

    assert result["link_removed"] is False
    assert result["intake"]["status"] == "pending"


async def test_undo_leaves_another_report_link_alone(db, events) -> None:
    project, _, triage, bug = _world(db)
    first = _captured(db, project, triage, title="Once")
    second = _captured(db, project, triage, title="Twice")
    await _attach(first, bug)
    await _attach(second, bug)

    await pm_intake.undo_duplicate_intake(str(first.id), user=USER)

    (left,) = _links(db)
    assert str(left["source_task_id"]) == str(second.id)
    assert await pm_intake.report_count(db, str(bug.id)) == 2


async def test_undo_needs_a_duplicate(db, events) -> None:
    project, _, triage, _bug = _world(db)
    item = _captured(db, project, triage)

    with pytest.raises(HTTPException) as exc:
        await pm_intake.undo_duplicate_intake(str(item.id), user=USER)
    assert exc.value.status_code == 422
    assert "pending" in str(exc.value.detail)


async def test_undo_on_an_unseen_item_is_404(db, events) -> None:
    project, todo = _workspace(db, subject=None)
    triage = _triage(db, project)
    bug = db.seed_task(project.id, todo.id, title="Known bug")
    item = _captured(db, project, triage)
    await _attach(item, bug)
    member = member_user("colleague@fracktal.in")

    with pytest.raises(HTTPException) as exc:
        await pm_intake.undo_duplicate_intake(str(item.id), user=member)
    assert exc.value.status_code == 404
    assert len(_links(db)) == 1
