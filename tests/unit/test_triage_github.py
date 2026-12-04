"""The triage verdict of a GitHub item, hermetic (WS-SF SF-7b, task 4585).

Spec: ``project-docs/specs/software_factory.md`` §3.3c.
Code: ``gateway/align/triage.py`` and ``github_issues.payer_admins``.

A GitHub item has ``system:github`` as its ``created_by``. The payer and the
member of the run is the admin who turned the repo on, while that admin is
active. GitHub items take at most :data:`triage.GITHUB_DAILY_CAP` units a
day, inside :data:`triage.DAILY_CAP`. The sub-cap unit comes FIRST.

**The mutations (R7).** Each line below makes a named test go red.

* M1. ``triage.run_job``: take the payer from ``created_by`` for a GitHub
  item. ``test_a_github_item_pays_with_the_admin_and_runs_as_the_admin``
  goes red.
* M2. ``triage._reserve``: reserve the org unit before the sub-cap unit.
  ``test_a_full_github_sub_cap_takes_no_member_unit`` goes red.
* M3. ``triage.active_admin``: drop the ``departed`` check.
  ``test_a_departed_admin_spends_nothing`` goes red.

The real SQL runs in ``tests/unit/test_triage_github_r8.py``.
"""

# ruff: noqa: F811 - the fixture gate comes in by import and is used as an argument
from __future__ import annotations

import asyncio
import inspect
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway import github_issues
from gateway.align import triage, trigger
from gateway.jobs import daily_cap

from tests.unit.test_alignment_findings import (  # noqa: F401 - gate is a fixture
    ITEM,
    MEMBER,
    NEW,
    ORG,
    PROJECT,
    TASK,
    Box,
    gate,
)

ADMIN = "admin@sf7b.test"
GITHUB_ITEM = replace(ITEM, created_by="system:github", source="github",
                      source_ref="acme/app#7", github=True)


def _github_box(monkeypatch: Any, *, admins: list[str] | None = None,
                left: frozenset[str] = frozenset(), **kw: Any) -> Box:
    """A :class:`Box` for one GitHub item. ``admins`` is what the repo read
    gives. ``left`` names the members who left."""
    box = Box(monkeypatch, item=GITHUB_ITEM, **kw)
    box.departed_reads = []
    box.defaults = []

    async def github_admins(db: Any, org: str, task_id: str) -> list[str]:
        return list(admins if admins is not None else [ADMIN])

    async def departed(org: str, member: str) -> str | None:
        box.departed_reads.append(member)
        return "left" if member in left else None

    async def default_project_for_task(db: Any, org: str, task_id: str) -> str | None:
        box.defaults.append(task_id)
        return PROJECT

    monkeypatch.setattr(triage, "github_admins", github_admins)
    monkeypatch.setattr(triage, "departed", departed)
    monkeypatch.setattr(github_issues, "default_project_for_task", default_project_for_task)
    return box


def _gh_key() -> str:
    return f"cc:{ORG}:{triage.GITHUB_CAP_NAMESPACE}:requests:{daily_cap.utc_date()}"


def test_a_github_item_pays_with_the_admin_and_runs_as_the_admin(
        gate: Any, monkeypatch: Any) -> None:
    """The admin is the payer AND the member of the run. ``created_by`` is
    ``system:github`` and the Box would answer MEMBER for it."""
    box = _github_box(monkeypatch, verdict=NEW)
    box.run()
    (kw,) = box.verdict_calls
    assert kw["member"] == ADMIN and kw["payer"] == ADMIN
    assert box.departed_reads == [ADMIN]
    assert box.written == [(NEW, "live")]


def test_the_linked_project_is_the_default_place(gate: Any, monkeypatch: Any) -> None:
    """Part 2 of task 4585 is SF-7a's: the job passes the linked project."""
    box = _github_box(monkeypatch, verdict=NEW)
    box.run()
    (kw,) = box.verdict_calls
    assert kw["default_project_id"] == PROJECT and box.defaults == [TASK]


def test_one_check_takes_one_github_unit_and_one_org_unit(
        gate: Any, monkeypatch: Any) -> None:
    box = _github_box(monkeypatch, verdict=NEW)
    box.run()
    assert box.redis.store[_gh_key()] == "1" and box.redis.store[box.key()] == "1"
    member = Box(monkeypatch, verdict=NEW)
    member.run()
    assert _gh_key() not in member.redis.store, "a member item takes no GitHub unit"


def test_a_full_github_sub_cap_takes_no_member_unit(gate: Any, monkeypatch: Any) -> None:
    """Over the sub-cap: no org unit, no embed, no model call, and the job
    queues itself for the next UTC day."""
    box = _github_box(monkeypatch, verdict=NEW)
    box.redis.store[_gh_key()] = str(triage.GITHUB_DAILY_CAP)
    box.run()
    assert box.asked == [] and box.embeds == 0 and box.written == []
    assert box.key() not in box.redis.store, "the org unit stays free for members"
    assert box.redis.store[_gh_key()] == str(triage.GITHUB_DAILY_CAP)
    (again,) = box.enqueued
    assert again["kind"] == trigger.TRIAGE_KIND
    assert again["dedupe_key"] == trigger.triage_dedupe_key(TASK, GITHUB_ITEM.digest)
    assert again["run_at"] == daily_cap.next_utc_day(datetime.now(UTC))
    assert triage.GITHUB_DAILY_CAP == 100 < triage.DAILY_CAP


def test_a_refused_org_unit_keeps_the_github_unit(gate: Any, monkeypatch: Any) -> None:
    """The no-give-back rule: the sub-cap counter may read high, never low."""
    box = _github_box(monkeypatch, verdict=NEW, used=triage.DAILY_CAP)
    box.run()
    assert box.asked == [] and box.embeds == 0 and box.written == []
    assert box.redis.store[_gh_key()] == "1"
    assert box.redis.store[box.key()] == str(triage.DAILY_CAP)
    assert len(box.enqueued) == 1


def test_the_reserve_order_is_sub_cap_first(gate: Any, monkeypatch: Any) -> None:
    order: list[str] = []

    async def reserve(namespace: str, org: str, day: str, cap: int, **_: Any) -> bool:
        order.append(namespace)
        return True

    monkeypatch.setattr(daily_cap, "reserve", reserve)
    hook = triage._reserve(ORG, triage._Cap(), github=True)
    assert asyncio.run(hook()) is True
    assert order == [triage.GITHUB_CAP_NAMESPACE, triage.CAP_NAMESPACE]


@pytest.mark.parametrize("admins", [[ADMIN], [], ["", "system:github"]])
def test_a_departed_or_missing_admin_spends_nothing(
        gate: Any, monkeypatch: Any, admins: list[str]) -> None:
    box = _github_box(monkeypatch, admins=admins, left=frozenset({ADMIN}), verdict=NEW)
    box.run()
    assert box.verdict_calls == [] and box.asked == [] and box.embeds == 0
    assert box.written == [] and box.redis.store == {} and box.completed == 1


def test_a_departed_admin_spends_nothing(gate: Any, monkeypatch: Any) -> None:
    box = _github_box(monkeypatch, left=frozenset({ADMIN}), verdict=NEW)
    box.run()
    assert box.departed_reads == [ADMIN]
    assert box.verdict_calls == [] and box.redis.store == {}


def test_a_failed_admin_read_pays_with_the_next_admin(monkeypatch: Any) -> None:
    async def departed(org: str, member: str) -> str | None:
        if member == ADMIN:
            raise RuntimeError("identity read failed")
        return None

    monkeypatch.setattr(triage, "departed", departed)
    other = "second@sf7b.test"
    assert asyncio.run(triage.active_admin(ORG, [ADMIN, other])) == other
    assert asyncio.run(triage.active_admin(ORG, [ADMIN])) is None


def test_no_installation_gives_no_admin_and_sends_no_repo_sql(monkeypatch: Any) -> None:
    async def none(db: Any, org: str) -> None:
        return None

    class NoSql:
        async def execute(self, *a: Any, **k: Any) -> Any:
            raise AssertionError("the repo read ran without an installation")

    monkeypatch.setattr(github_issues, "current_installation", none)
    assert asyncio.run(triage.github_admins(NoSql(), ORG, TASK)) == []


def test_the_triage_read_passes_the_installation(monkeypatch: Any) -> None:
    seen: list[dict[str, Any]] = []

    async def installation(db: Any, org: str) -> int:
        return 77

    class Db:
        async def execute(self, sql: Any, params: dict[str, Any]) -> Any:
            seen.append({"sql": str(sql), **params})
            return SimpleNamespace(fetchall=lambda: [
                SimpleNamespace(enabled_by=ADMIN), SimpleNamespace(enabled_by=None)])

    monkeypatch.setattr(github_issues, "current_installation", installation)
    assert asyncio.run(triage.github_admins(Db(), ORG, TASK)) == [ADMIN]
    assert seen[0]["i"] == 77 and "r.installation_id = :i" in seen[0]["sql"]
    seen.clear()
    assert asyncio.run(github_issues.payer_admins(Db(), ORG, TASK)) == [ADMIN]
    assert "installation_id" not in seen[0]["sql"], "the vector job keeps its rule"


def test_one_payer_read_serves_both_jobs() -> None:
    from gateway.routes.projects import task_vectors

    assert not hasattr(task_vectors, "_GITHUB_PAYER_SQL")
    assert "github_issues.payer_admins" in inspect.getsource(task_vectors.read_state)
    assert "enabled_by FROM" not in inspect.getsource(task_vectors)
    assert "enabled_by FROM" not in inspect.getsource(triage)


def test_a_github_edit_enqueues_no_triage(monkeypatch: Any) -> None:
    """A changed issue text reaches the task through ``update_row``, not
    through ``tasks.patch_task``. So no triage job follows it."""
    queued: list[Any] = []
    wrote: list[dict[str, Any]] = []

    async def enqueue_triage(*a: Any, **k: Any) -> None:
        queued.append(a)

    async def enqueue(*a: Any, **k: Any) -> None:
        queued.append(a)

    async def update_row(db: Any, table: str, task_id: str, values: dict) -> Any:
        wrote.append(values)
        return SimpleNamespace(title=values.get("title"),
                               description=values.get("description"))

    async def type_for(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(trigger, "enqueue_triage", enqueue_triage)
    monkeypatch.setattr(trigger.queue, "enqueue", enqueue)
    monkeypatch.setattr(github_issues, "update_row", update_row)
    monkeypatch.setattr(github_issues, "_type_for", type_for)
    task = SimpleNamespace(id=TASK, archived_at=None, title="Old", description="Old body",
                           type_id=None, root_project_id=PROJECT)
    now = datetime.now(UTC)
    issue = github_issues.Issue(number=7, title="New", body="New body", state="open",
                                labels=frozenset(), updated_at=now, created_at=now)
    marked = github_issues._Marks(written=github_issues.text_hash("Old", "Old body"),
                                  written_type=None, reopened_at=None)
    asyncio.run(github_issues._apply_text(
        SimpleNamespace(), ORG, task, "acme/app", issue, marked,
        github_issues.IssueOutcome(), category=github_issues.TRIAGE_CATEGORY,
        changed=True))
    assert wrote and wrote[0]["description"] == "New body"
    assert queued == []
    src = inspect.getsource(github_issues)
    assert "enqueue_triage" not in src and "align.trigger" not in src
    assert MEMBER != ADMIN
