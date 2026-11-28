"""WS-MCP SW-119 — where the work of a task is (the pure order).

``gateway/routes/projects/work_stage.py`` holds ONE function,
:func:`work_stage`, that orders the stages of a task from its records. This
table pins each stage, the two holds and the order when several records
exist. Each record is a plain dict, so no database runs here. The R8 half is
``test_work_stage_r8.py``.

R7, the mutations (each turns a row here red):

* **S1** ``STAGES`` swaps ``ci`` and ``merge_queue`` -> ``merge_queue_beats_ci``.
* **S2** ``_held`` checks ``failed`` before ``waiting_on_person`` ->
  ``person_beats_failed``.
* **S3** ``_held`` drops the ``path_at`` guard -> ``failed_after_merge``.
* **S4** the holds run for a finished task -> ``done_task_no_hold``.
* **S5** a closed pull request proves ``pr_open`` -> ``closed_pr_proves_nothing``.
* **S6** ``stage_since`` takes the newest record -> ``since_is_earliest``.
* **S7** a ``release`` job proves ``released`` -> ``release_job_is_a_claim``.
* **S8** an ended run proves ``building`` -> ``ended_run_proves_nothing``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from gateway.routes.projects import work_stage as ws

BASE = datetime(2026, 11, 28, 10, 0, tzinfo=UTC)
PR = "https://github.com/acme/widgets/pull/7"
PR2 = "https://github.com/acme/widgets/pull/8"
CI = "https://github.com/acme/widgets/actions/runs/1"
CI2 = "https://github.com/acme/widgets/actions/runs/2"
MQ = "https://ci.example.test/queue/3"
REL = "https://ci.example.test/release/9"


def t(minutes: int) -> datetime:
    return BASE + timedelta(minutes=minutes)


def iso(minutes: int) -> str:
    return t(minutes).isoformat()


def run(status: str = "in_progress", at: int = 0, **more: Any) -> dict[str, Any]:
    return {"id": f"r{at}", "status": status, "created_at": t(at), "started_at": t(at),
            "last_activity_at": t(at), "ask_at": None, "waits_on_member": False, **more}


def sub(label: str, at: int, status: str = "in_progress") -> dict[str, Any]:
    return {"id": f"s{at}", "job_kind": None, "agent_label": label, "status": status,
            "created_at": t(at), "started_at": t(at), "ended_at": None, "external_link": None}


def job(kind: str, at: int, status: str = "in_progress", link: str | None = None,
        ended: int | None = None) -> dict[str, Any]:
    return {"id": f"j{at}", "job_kind": kind, "agent_label": None, "status": status,
            "created_at": t(at), "started_at": t(at),
            "ended_at": t(ended) if ended is not None else None, "external_link": link}


def pr(state: str | None, at: int, url: str = PR, merged: int | None = None) -> dict[str, Any]:
    return {"kind": "pull_request", "url": url, "state": state, "created_at": t(at),
            "updated_at": t(at), "merged_at": t(merged) if merged is not None else None}


def want(stage: str | None, since: int | None, link: str | None) -> dict[str, Any]:
    return {"stage": stage, "stage_since": iso(since) if since is not None else None,
            "stage_link": link}


CASES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    ("nothing", {}, want(None, None, None)),
    ("ended_run_proves_nothing", {"runs": [run("completed", 1)]}, want(None, None, None)),
    ("building", {"runs": [run(at=1)]}, want("building", 1, None)),
    ("verifying", {"runs": [run(at=1)], "children": [sub("Verifier (Sonnet)", 5)]},
     want("verifying", 5, None)),
    ("reviewing_by_child", {"runs": [run(at=1)],
                            "children": [sub("verifier", 5, "completed"),
                                         sub("diff-reviewer", 9)]},
     want("reviewing", 9, None)),
    ("reviewing_by_job", {"runs": [run(at=1)],
                          "children": [job("review", 6, link="https://r.example.test/6")]},
     want("reviewing", 6, "https://r.example.test/6")),
    ("plain_child_is_building", {"runs": [run(at=1)], "children": [sub("implementer", 4)]},
     want("building", 1, None)),
    ("pr_open", {"runs": [run(at=1)], "children": [sub("reviewer", 3)],
                 "refs": [pr("open", 10)]}, want("pr_open", 10, PR)),
    ("pr_not_read_yet", {"refs": [pr(None, 10)]}, want("pr_open", 10, PR)),
    ("closed_pr_proves_nothing", {"refs": [pr("closed", 10)]}, want(None, None, None)),
    ("ci_github_action", {"refs": [pr("open", 10)],
                          "children": [job("github_action", 12, link=CI)]},
     want("ci", 12, CI)),
    ("ci_local", {"refs": [pr("draft", 10)], "children": [job("ci_local", 13, "completed")]},
     want("ci", 13, None)),
    ("merge_queue_beats_ci", {"refs": [pr("open", 10)],
                              "children": [job("github_action", 12, "completed", link=CI),
                                           job("merge_queue", 20, link=MQ)]},
     want("merge_queue", 20, MQ)),
    ("merged_by_state", {"runs": [run(at=1)], "refs": [pr("merged", 10, merged=30)],
                         "children": [job("merge_queue", 20, "completed", link=MQ)]},
     want("merged", 30, PR)),
    ("merged_by_merged_at", {"refs": [pr("open", 10, merged=31)]}, want("merged", 31, PR)),
    ("merged_done_task", {"refs": [pr("merged", 10, merged=32)], "category": "done"},
     want("merged", 32, PR)),
    ("released", {"refs": [pr("merged", 10, merged=30)],
                  "releases": [{"pull_requests": [PR], "released_at": t(40),
                                "live_at": None, "link": REL}]},
     want("released", 40, REL)),
    ("live", {"refs": [pr("merged", 10, merged=30)],
              "releases": [{"pull_requests": [PR], "released_at": t(40),
                            "live_at": t(45), "link": REL}]},
     want("live", 45, REL)),
    ("release_of_other_pr", {"refs": [pr("merged", 10, merged=30)],
                             "releases": [{"pull_requests": [PR2], "released_at": t(40),
                                           "live_at": t(45), "link": REL}]},
     want("merged", 30, PR)),
    ("release_job_is_a_claim", {"refs": [pr("merged", 10, merged=30)],
                                "children": [job("release", 35, "completed", link=REL)]},
     want("merged", 30, PR)),
    # The holds.
    ("waiting_on_person_ask", {"runs": [run("awaiting", 1, ask_at=t(7))],
                               "refs": [pr("open", 10)]},
     want("waiting_on_person", 7, None)),
    ("waiting_on_member", {"runs": [run(at=1, waits_on_member=True, last_activity_at=t(8))]},
     want("waiting_on_person", 8, None)),
    ("failed", {"refs": [pr("open", 10)],
                "children": [job("github_action", 12, "failed", link=CI, ended=14)]},
     want("failed", 14, CI)),
    ("failed_only_if_newest", {"refs": [pr("open", 10)],
                               "children": [job("github_action", 12, "failed", link=CI),
                                            job("github_action", 16, link=CI2)]},
     want("ci", 12, CI2)),
    ("person_beats_failed", {"runs": [run("awaiting", 1, ask_at=t(20))],
                             "children": [job("ci_local", 12, "failed", ended=14)]},
     want("waiting_on_person", 20, None)),
    ("failed_after_merge", {"refs": [pr("merged", 10, merged=30)],
                            "children": [job("github_action", 40, "failed", link=CI)]},
     want("merged", 30, PR)),
    ("done_task_no_hold", {"runs": [run("awaiting", 1, ask_at=t(7))],
                           "children": [job("ci_local", 12, "failed")],
                           "category": "done"},
     want("ci", 12, None)),
    # The order when several records prove one stage.
    ("since_is_earliest", {"refs": [pr("open", 10), pr("open", 15, url=PR2)]},
     want("pr_open", 10, PR2)),
    ("ci_reruns", {"refs": [pr("open", 10)],
                   "children": [job("github_action", 12, "completed", link=CI),
                                job("ci_local", 18, "completed", link=CI2)]},
     want("ci", 12, CI2)),
    # The name rule: a word must start with "verif" or "review".
    ("preview_is_not_review", {"runs": [run(at=1)], "children": [sub("preview-capture", 4)]},
     want("building", 1, None)),
    ("unverified_is_not_verify", {"runs": [run(at=1)], "children": [sub("unverified-fix", 4)]},
     want("building", 1, None)),
    ("reviewer_after_a_dash", {"runs": [run(at=1)], "children": [sub("opus-reviewer", 4)]},
     want("reviewing", 4, None)),
    # The tie of the newest job: the same created_at, the later ended_at wins.
    ("tie_goes_to_later_end", {"refs": [pr("open", 10)],
                               "children": [{**job("ci_local", 12, "completed", ended=20),
                                             "id": "z"},
                                            {**job("ci_local", 12, "failed", link=CI,
                                                   ended=25), "id": "a"}]},
     want("failed", 25, CI)),
    ("tie_then_highest_id", {"refs": [pr("open", 10)],
                             "children": [{**job("ci_local", 12, "failed", link=CI,
                                                 ended=20), "id": "a"},
                                          {**job("ci_local", 12, "completed", link=CI2,
                                                 ended=20), "id": "b"}]},
     want("ci", 12, CI2)),
]


@pytest.mark.parametrize(("name", "given", "expected"), CASES, ids=[c[0] for c in CASES])
def test_the_stage_table(name: str, given: dict[str, Any], expected: dict[str, Any]) -> None:
    assert ws.work_stage(**given) == expected, name


def test_the_order_is_the_delivery_path() -> None:
    assert ws.STAGES == ("building", "verifying", "reviewing", "pr_open", "ci",
                         "merge_queue", "merged", "released", "live")
    assert ws.HOLDS == ("waiting_on_person", "failed")
    assert ws.STAGE_KEYS == ("stage", "stage_since", "stage_link")


def test_each_job_kind_has_a_stage_rule() -> None:
    """A new job kind of SW-116 must get a rule here."""
    from gateway.routes.projects.agent_runs import JOB_KINDS

    assert set(ws.JOB_STAGE) == set(JOB_KINDS)


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def fetchall(self) -> list[Any]:
        return self._rows


class _FakeDB:
    """Answers the four statements of :func:`ws.task_stages` by their text,
    and records each one that ran."""

    def __init__(self, task: str) -> None:
        self.task = task
        self.ran: list[str] = []

    async def execute(self, stmt: Any, params: dict[str, Any]) -> _FakeResult:
        from types import SimpleNamespace as NS

        sql = str(stmt)
        self.ran.append(sql)
        if sql == ws._RUNS_SQL:
            return _FakeResult([NS(**run(at=1), task_id=self.task)])
        if sql == ws._CHILDREN_SQL:
            return _FakeResult([NS(**sub("verifier", 5), parent_run_id="r1")])
        if sql == ws._REFS_SQL:
            return _FakeResult([NS(**pr("open", 10), task_id=self.task)])
        if sql == ws._CATEGORY_SQL:
            return _FakeResult([NS(id=self.task, category="todo")])
        raise AssertionError(sql)


@pytest.mark.parametrize(("enabled", "stage"), [(True, "pr_open"), (False, "pr_open")])
def test_the_runs_flag_off_reads_no_run(monkeypatch, enabled: bool, stage: str) -> None:
    """With the runs flag off, the read sends no run or child statement. The
    references still prove ``pr_open`` and ``merged``, and no stage comes
    from a run. Mutation: drop the ``agent_runs_enabled()`` test."""
    import asyncio

    monkeypatch.setattr(ws, "agent_runs_enabled", lambda: enabled)
    db = _FakeDB("t1")
    got = asyncio.run(ws.task_stages(db, ["t1"]))
    assert got["t1"]["stage"] == stage
    assert (ws._RUNS_SQL in db.ran) is enabled
    assert (ws._CHILDREN_SQL in db.ran) is enabled


def test_the_runs_flag_off_keeps_merged_and_drops_run_stages(monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace as NS

    monkeypatch.setattr(ws, "agent_runs_enabled", lambda: False)

    class _Merged(_FakeDB):
        async def execute(self, stmt: Any, params: dict[str, Any]) -> _FakeResult:
            if str(stmt) == ws._REFS_SQL:
                self.ran.append(str(stmt))
                return _FakeResult([NS(**pr("merged", 10, merged=30), task_id=self.task)])
            return await super().execute(stmt, params)

    assert asyncio.run(ws.task_stages(_Merged("t1"), ["t1"]))["t1"] == want("merged", 30, PR)

    class _NoRefs(_FakeDB):
        async def execute(self, stmt: Any, params: dict[str, Any]) -> _FakeResult:
            if str(stmt) == ws._REFS_SQL:
                return _FakeResult([])
            return await super().execute(stmt, params)

    # The fake has an open run and a verifier, but the flag hides both.
    assert asyncio.run(ws.task_stages(_NoRefs("t1"), ["t1"]))["t1"] == want(None, None, None)


class _NoDB:
    """A session that refuses each statement."""

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        raise AssertionError(f"a statement ran: {stmt}")


def test_get_task_is_dark_while_the_map_flag_is_off(monkeypatch) -> None:
    """With ``AGENT_MAP_ORGS`` off for the org, ``attach_work_stage`` adds no
    key and sends no statement. Mutation: drop the flag test."""
    import asyncio

    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
    rows = [{"id": "t1"}]
    asyncio.run(ws.attach_work_stage(_NoDB(), rows, organization_id="org-1"))
    assert rows == [{"id": "t1"}]
    monkeypatch.setattr(get_settings(), "agent_map_orgs", "org-2")
    asyncio.run(ws.attach_work_stage(_NoDB(), rows, organization_id="org-1"))
    assert rows == [{"id": "t1"}]


def test_get_task_reads_the_stage_while_the_map_flag_is_on(monkeypatch) -> None:
    import asyncio

    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "agent_map_orgs", "org-1")
    monkeypatch.setattr(ws, "agent_runs_enabled", lambda: True)
    db = _FakeDB("t1")
    rows = [{"id": "t1"}]
    asyncio.run(ws.attach_work_stage(db, rows, organization_id="org-1"))
    assert rows[0]["stage"] == "pr_open" and ws._REFS_SQL in db.ran
    assert set(ws.STAGE_KEYS) <= set(rows[0])


def test_the_children_cap_holds_per_task() -> None:
    """The child read caps the children of each task, not of the whole read,
    so a busy task never pushes another task out. Mutation: go back to one
    ``LIMIT`` over the whole read. The R8 half is in ``test_work_stage_r8.py``."""
    assert "PARTITION BY p.task_id" in ws._CHILDREN_SQL
    assert "n <= :per_task" in ws._CHILDREN_SQL
    assert "LIMIT" not in ws._CHILDREN_SQL
    assert ws._CHILDREN_SQL.count(ws.BOUND_ORG_SQL) == 2


def test_a_row_object_reads_as_a_dict() -> None:
    from types import SimpleNamespace

    got = ws.work_stage(refs=[SimpleNamespace(**pr("open", 10))])
    assert got == want("pr_open", 10, PR)


def test_no_release_record_exists_yet() -> None:
    """SW-72 has no store on main. The hook returns no record, so ``released``
    and ``live`` never show. When SW-72 lands, this test changes with it."""
    import asyncio

    assert asyncio.run(ws.release_records(None, ["t"])) == {}


def test_the_edge_copies_the_stage_words() -> None:
    """The edge holds a copy of the words (as for the job kinds), and shapes
    the three fields."""
    pytest.importorskip("agent_edge.tools", reason="agent_edge not installed")
    from agent_edge import tools

    assert tools.WORK_STAGES == ws.STAGES + ws.HOLDS
    assert tools.WORK_STAGE_KEYS == ws.STAGE_KEYS
    assert tools.work_stage({"stage": "ci", "stage_since": iso(1), "stage_link": CI}) == {
        "stage": "ci", "stage_since": iso(1), "stage_link": CI}
    assert tools.work_stage({"stage": "shipped!", "stage_link": "javascript:alert(1)"}) == {
        "stage": None, "stage_since": None,
        "stage_link": {"untrusted_text": "javascript:alert(1)"}}
    assert tools.work_stage({}) == dict.fromkeys(tools.WORK_STAGE_KEYS)


def test_no_arm_of_the_read_filters_on_display_data() -> None:
    """The label, the machine, the model and the job kind are display data
    (``test_agent_label_fence.py``). The read selects them and never filters
    on them, and it reaches a child only through a run of a passed task.
    Mutation: add ``AND c.agent_label IS NOT NULL`` to ``_CHILDREN_SQL``."""
    import re

    display = re.compile(r"\b(?:agent_label|agent_host|agent_host_kind|agent_model|"
                         r"dispatched_by_run_id|job_kind)\b")
    for sql in (ws._RUNS_SQL, ws._CHILDREN_SQL, ws._REFS_SQL, ws._CATEGORY_SQL):
        for arm in re.split(r"\b(?:WHERE|JOIN|ON)\b", sql)[1:]:
            assert not display.search(arm.split("SELECT")[0]), arm
    assert "c.parent_run_id = ANY(CAST(:runs AS uuid[]))" in ws._CHILDREN_SQL
    assert "r.task_id = ANY(CAST(:ids AS uuid[]))" in ws._RUNS_SQL
