"""WS-SF SF-4 (task 4310) — attach a report to a known bug, and undo it.

Spec: ``project-docs/specs/software_factory.md`` §3.4.

Hermetic, as ``test_projects_intake.py``: route functions called directly
against ``_projects_fakes.FakeProjectsDB``. The real SQL runs in
``test_projects_intake_attach_r8.py`` (R8).

The direction of a report link: ``source_task_id`` is the intake item,
``target_task_id`` is the known bug. SF-4b (task 4415): the count is
``relations.report_counts``, of the reports that the reader can open.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from gateway.routes.projects import intake as pm_intake
from gateway.routes.projects import relations as pm_relations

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
    bind_db(monkeypatch, fake, (*MODULES, pm_relations))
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


def _reported(db, bug) -> list[dict]:
    return [a for a in _bug_activities(db, bug)
            if a.get("body") == pm_intake.REPORTED_AGAIN_BODY]


async def _count(bug, *, user=USER) -> int:
    """The report count of *bug*, as *user* reads it on the relations read."""
    return (await pm_relations.get_relations(str(bug.id), user=user))["report_count"]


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
    (reported,) = _reported(db, bug)
    assert reported["meta"]["reporter_label"] == "owner@fracktal.in"
    # SF-4b: the row stores no number. Each reader has their own count.
    assert "report_count" not in reported["meta"]
    # The ruling on the ITEM records the link, for the undo.
    (ruling,) = [a for a in db.activities("system")
                 if str(a["task_id"]) == str(item.id)
                 and a["meta"].get("intake") == "duplicate"]
    assert ruling["meta"]["attached"] is True
    assert ruling["meta"]["link_id"] == str(link["id"])
    assert ruling["meta"]["attached_link_preexisting"] is False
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
    assert await _count(bug) == 3


async def test_the_count_reads_only_links_that_point_at_the_bug(db, events) -> None:
    """The direction is tested: a link FROM the bug adds nothing."""
    project, todo, _, bug = _world(db)
    other = db.seed_task(project.id, todo.id, title="Other")
    db.seed("pm_task_links", source_task_id=bug.id, target_task_id=other.id,
            link_type="duplicates")
    db.seed("pm_task_links", source_task_id=other.id, target_task_id=bug.id,
            link_type="relates_to")
    assert await _count(bug) == 1
    assert await _count(other) == 2


SECRET_REF = "board-only-thread-" + "x" * 200 + "-salaries"


async def test_the_bug_row_holds_no_item_id_and_no_source_ref(db, events) -> None:
    """P2-1. A reader of the bug may not see the item, and no read filters a
    `system` row. So the row holds the count and the source word only."""
    project, _, triage, bug = _world(db)
    item = db.seed_task(project.id, triage.id, title="From mail")
    db.seed("pm_intake", task_id=item.id, status="pending",
            created_by="owner@fracktal.in", source="email", source_ref=SECRET_REF)

    await _attach(item, bug)

    (reported,) = _reported(db, bug)
    meta = {k: v for k, v in reported["meta"].items() if k != "via"}
    assert set(meta) == {"reporter_label"}
    assert meta["reporter_label"] == "email"
    dumped = repr(reported)
    assert str(item.id) not in dumped
    assert "board-only-thread" not in dumped


async def test_a_long_source_word_is_cut_to_80(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = db.seed_task(project.id, triage.id, title="From a long source")
    db.seed("pm_intake", task_id=item.id, status="pending",
            created_by="owner@fracktal.in", source="s" * 300, source_ref="r")

    await _attach(item, bug)

    (reported,) = _reported(db, bug)
    assert reported["meta"]["reporter_label"] == "s" * pm_intake.MAX_REPORTER_LABEL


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
    assert await _count(bug) == 1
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
    assert await _count(bug) == 2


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


def _hand_link(db, item, bug) -> None:
    db.seed("pm_task_links", source_task_id=item.id, target_task_id=bug.id,
                   link_type="duplicates")


async def test_undo_after_a_plain_ruling_keeps_a_hand_made_link(db, events) -> None:
    """P2-3. An old ruling names no link, so the undo removes none."""
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage)
    _hand_link(db, item, bug)
    await _attach(item, bug, attach=False)

    result = await pm_intake.undo_duplicate_intake(str(item.id), user=USER)

    assert len(_links(db)) == 1
    assert result["link_removed"] is False and result["link_kept"] is False
    assert result["intake"]["status"] == "pending"


async def test_undo_after_an_attach_that_reused_a_hand_made_link_keeps_it(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage)
    _hand_link(db, item, bug)
    await _attach(item, bug)
    (ruling,) = [a for a in db.activities("system")
                 if a["meta"].get("intake") == "duplicate"]
    assert ruling["meta"]["attached_link_preexisting"] is True

    result = await pm_intake.undo_duplicate_intake(str(item.id), user=USER)

    assert len(_links(db)) == 1
    assert result["link_kept"] is True and result["link_removed"] is False
    assert result["intake"]["status"] == "pending"
    assert result["task"]["archived_at"] is None


async def test_undo_removes_only_the_link_id_of_the_ruling(db, events) -> None:
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage)
    result = await _attach(item, bug)
    # Another link of the item that the attach did not write.
    other = db.seed_task(project.id, triage.id, title="Other bug")
    db.seed("pm_task_links", source_task_id=item.id, target_task_id=other.id,
            link_type="duplicates")

    await pm_intake.undo_duplicate_intake(str(item.id), user=USER)

    left = _links(db)
    assert [str(r["target_task_id"]) for r in left] == [str(other.id)]
    assert result["link_id"] not in {str(r["id"]) for r in left}


async def test_a_link_that_cannot_be_removed_is_404_before_any_write(
    db, events, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P2-2. A signed agent whose pin hides the far end: the DELETE matches
    nothing. The undo answers 404 and restores nothing."""
    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage)
    await _attach(item, bug)

    async def hidden_far_end(*_args, **_kwargs) -> bool:
        return False

    monkeypatch.setattr(pm_intake, "delete_task_link", hidden_far_end)
    with pytest.raises(HTTPException) as exc:
        await pm_intake.undo_duplicate_intake(str(item.id), user=USER)
    assert exc.value.status_code == 404
    assert len(_links(db)) == 1
    assert db.rows("pm_intake")[0]["status"] == "duplicate"
    row = next(r for r in db.rows("pm_tasks") if str(r["id"]) == str(item.id))
    assert row["archived_at"] is not None


async def test_undo_refuses_an_archive_after_the_ruling(db, events) -> None:
    """P3. An archive after the ruling has its own reason. The undo keeps it."""
    from datetime import timedelta

    project, _, triage, bug = _world(db)
    item = _captured(db, project, triage)
    await _attach(item, bug)
    row = next(r for r in db.rows("pm_tasks") if str(r["id"]) == str(item.id))
    row["archived_at"] = row["archived_at"] + timedelta(hours=1)

    with pytest.raises(HTTPException) as exc:
        await pm_intake.undo_duplicate_intake(str(item.id), user=USER)
    assert exc.value.status_code == 422
    assert "archived again" in str(exc.value.detail)
    assert len(_links(db)) == 1


_LOCKED = "SELECT * FROM pm_intake WHERE task_id = CAST(:tid AS uuid) FOR UPDATE"


async def test_each_ruling_locks_the_wrapper_and_the_reads_do_not(db, events) -> None:
    """P2-4. Two rulings on one item run one after the other."""
    project, todo, triage, bug = _world(db)
    accepted = _captured(db, project, triage)
    declined = _captured(db, project, triage)
    doubled = _captured(db, project, triage)
    snoozed = _captured(db, project, triage)

    def locked_since(mark: int) -> int:
        return sum(1 for st in db.statements[mark:] if _LOCKED in st)

    for act in (
        lambda: pm_intake.accept_intake(
            str(accepted.id), pm_intake.AcceptIn(status_id=str(todo.id)), user=USER),
        lambda: pm_intake.decline_intake(str(declined.id), user=USER),
        lambda: _attach(doubled, bug),
        lambda: pm_intake.snooze_intake(
            str(snoozed.id), pm_intake.SnoozeIn(until="2099-01-01T09:00:00Z"), user=USER),
        lambda: pm_intake.undo_duplicate_intake(str(doubled.id), user=USER),
    ):
        mark = len(db.statements)
        await act()
        assert locked_since(mark) == 1

    mark = len(db.statements)
    await pm_intake.list_intake(user=USER, page=page())
    await pm_intake.capture_intake(
        pm_intake.IntakeIn(project_id=str(project.id), title="Fresh"), user=USER)
    assert not any("FOR UPDATE" in st and "pm_intake" in st for st in db.statements[mark:])


async def test_the_relations_read_serves_the_report_count(db, events) -> None:
    """SF-4 rail ruling 2. The rail reads "N reports" from the relations
    read. SF-4b (owner ruling, 2026-11-30): it counts only the reports that
    the reader can open. A report from a hidden item counts for its owner."""
    project, _, triage, bug = _world(db)
    first = _captured(db, project, triage, title="Once")
    assert (await pm_relations.get_relations(str(bug.id), user=USER))["report_count"] == 1
    await _attach(first, bug)
    hidden = db.seed_project(name="Hidden", subject=None)
    theirs = db.seed_status(hidden.id, name="To do", category="todo")
    unseen = db.seed_task(hidden.id, theirs.id, title="Unseen report")
    db.seed("pm_task_links", source_task_id=unseen.id, target_task_id=bug.id,
            link_type="duplicates")
    member = member_user("colleague@fracktal.in")

    seen = await pm_relations.get_relations(str(bug.id), user=member)

    assert seen["report_count"] == 2
    assert str(unseen.id) not in {link["id"] for link in seen["links"]}
    assert await _count(bug) == 3


async def test_the_count_unions_merges_rulings_and_links_once_each(db, events) -> None:
    """SF-4b. A plain ruling, a hand-made link, an attach (a ruling AND a
    link, counted once) and a merge. With the bug: 5. A cycle of links ends."""
    project, todo, triage, bug = _world(db)
    plain = _captured(db, project, triage, title="Plain")
    await _attach(plain, bug, attach=False)
    hand = db.seed_task(project.id, todo.id, title="Hand")
    _hand_link(db, hand, bug)
    merged = db.seed_task(project.id, todo.id, title="Merged", merged_into_task_id=bug.id)
    assert merged is not None
    attached = _captured(db, project, triage, title="Attached")
    assert (await _attach(attached, bug))["report_count"] == 5
    assert await _count(bug) == 5
    # A cycle: the bug duplicates the hand-made task too. Each counts once.
    _hand_link(db, bug, hand)
    assert await _count(bug) == 5
    assert await _count(hand) == 5


async def test_the_count_is_one_statement_for_many_ids(db, events) -> None:
    project, todo, _, bug = _world(db)
    other = db.seed_task(project.id, todo.id, title="Other")
    _hand_link(db, other, bug)
    vis = SimpleNamespace(params={"vis_org": str(db.organization_id), "vis_email": "x",
                                  "vis_groups": []}, agent=None, unrestricted=True)
    mark = len(db.statements)
    counts = await pm_relations.report_counts(db, vis, [str(bug.id), str(other.id), ""])
    assert counts == {str(bug.id): 2, str(other.id): 1}
    assert len(db.statements) - mark == 1
    assert await pm_relations.report_counts(db, vis, []) == {}


def test_the_count_binds_each_step_and_each_arm() -> None:
    """SF-4b, D12. The visibility clause on the root (r) and on each step (c),
    the org on each arm, UNION and not UNION ALL, and the step cap."""
    from gateway.routes.projects import similar
    from gateway.routes.projects.core import Visibility

    vis = Visibility(unrestricted=False, email="m@x.test", groups=("org",),
                     organization_id="00000000-0000-0000-0000-0000000000aa")
    sql = pm_relations.report_counts_sql(vis)
    for alias in ("r", "c"):
        assert f"({alias}.organization_id = CAST(:vis_org AS uuid) AND ({alias}.project_id IN (" in sql
    for arm in ("m.organization_id = CAST(:vis_org AS uuid)",
                "i.organization_id = CAST(:vis_org AS uuid)",
                "l.organization_id = CAST(:vis_org AS uuid)"):
        assert arm in sql, arm
    # The walk itself is UNION, so a cycle ends. The arms of one step are
    # UNION ALL: the DISTINCT of the count takes a task once.
    assert "SELECT v.root, c.id, v.depth + 1 FROM rev v" in sql
    assert sql.split("FROM pm_tasks r ", 1)[1].split("SELECT v.root", 1)[0].rstrip().endswith(
        "UNION")
    assert "count(DISTINCT id)" in sql
    assert "v.depth < :report_hops" in sql
    # P2-1. Each step reads only the rows that point AT the task of the
    # step, on the indexed column. No arm of a step reads the whole org.
    assert "m.merged_into_task_id = v.id" in sql
    assert "l.target_task_id = v.id AND l.link_type = 'duplicates'" in sql
    # SF-4c (task 4606). The ruling arm is a step arm too, on the partial
    # index of migration 565. No set of the org is read before the walk.
    assert "i.duplicate_of_task_id = v.id AND i.status = 'duplicate'" in sql
    assert "MATERIALIZED" not in sql and "rulings" not in sql
    assert sql.startswith("WITH RECURSIVE rev (root, id, depth) AS (")
    assert "edges" not in sql
    assert pm_relations.REPORT_HOPS == similar.MAX_HOPS == 5
    # The ruling arm keeps its conditions.
    assert "i.status = 'duplicate'" in sql and "t.archived_at IS NOT NULL" in sql
    assert "t.merged_into_task_id IS NULL" in sql


def test_the_ruling_index_matches_the_ruling_arm() -> None:
    """SF-4c (task 4606). The migration that holds the index of the ruling
    arm, found by CONTENT (R1). Its predicate is the status condition of the
    arm, so the planner can use the partial index. Expand only (R6)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "infra" / "postgres"
    found = [f for f in root.glob("[0-9]*_*.sql")
             if "idx_pm_intake_duplicate_of" in f.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    body = found[0].read_text(encoding="utf-8")
    assert "SET lock_timeout = '5s';" in body
    assert ("CREATE INDEX IF NOT EXISTS idx_pm_intake_duplicate_of\n"
            "    ON pm_intake (duplicate_of_task_id)\n"
            "    WHERE status = 'duplicate';") in body
    assert "CONCURRENTLY" not in body.split("SET lock_timeout", 1)[1]
    assert "i.status = 'duplicate'" in pm_relations._RULING_STEP_SQL
