"""WS-MCP SW-119 — the system stages of a task (the read half of SW-71).

``gateway/routes/projects/work_stage.py`` holds ONE function,
:func:`work_stage`, that reads the nine SW-71 stages of a task from its
records, each with a state. This table pins the state of each stage, the
current stage (the first that is not passed, waived or na), the flag of a
person wait and the order when several records exist. Each record is a plain
dict, so no database runs here. The R8 half is ``test_work_stage_r8.py``.

R7, the mutations (each turns a row here red):

* **S1** a ``merge_queue`` job passes ``merge`` -> ``merge_in_queue``.
* **S2** ``current_of`` skips ``pending`` -> ``test_current_is_first_not_done``.
* **S3** ``current_of`` stops at ``waived`` -> ``test_waived_and_na_are_skipped``.
* **S4** the flag holds for a finished task -> ``test_done_task_no_wait``.
* **S5** a closed pull request passes ``build`` -> ``closed_pr_is_no_build``.
* **S6** the OLDEST record decides a stage -> ``ci_newest_decides``.
* **S7** a ``release`` job passes ``release`` -> ``release_job_is_a_claim``.
* **S8** ``preview-capture`` matches the reviewer word -> ``preview_is_not_review``.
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
RV = "https://r.example.test/6"


def t(minutes: int) -> datetime:
    return BASE + timedelta(minutes=minutes)


def iso(minutes: int | None) -> str | None:
    return t(minutes).isoformat() if minutes is not None else None


def run(status: str = "in_progress", at: int = 0, **more: Any) -> dict[str, Any]:
    return {"id": f"r{at}", "status": status, "created_at": t(at), "started_at": t(at),
            "last_activity_at": t(at), "ask_at": None, "waits_on_member": False, **more}


def sub(label: str, at: int, status: str = "in_progress", ended: int | None = None,
        cid: str | None = None) -> dict[str, Any]:
    return {"id": cid or f"s{at}", "job_kind": None, "agent_label": label, "status": status,
            "created_at": t(at), "started_at": t(at),
            "ended_at": t(ended) if ended is not None else None, "external_link": None}


def job(kind: str, at: int, status: str = "in_progress", link: str | None = None,
        ended: int | None = None, cid: str | None = None) -> dict[str, Any]:
    return {"id": cid or f"j{at}", "job_kind": kind, "agent_label": None, "status": status,
            "created_at": t(at), "started_at": t(at),
            "ended_at": t(ended) if ended is not None else None, "external_link": link}


def pr(state: str | None, at: int, url: str = PR, merged: int | None = None) -> dict[str, Any]:
    return {"kind": "pull_request", "url": url, "state": state, "created_at": t(at),
            "updated_at": t(at), "merged_at": t(merged) if merged is not None else None}


def st(state: str, since: int | None = None, link: str | None = None,
       detail: str | None = None) -> tuple[str, str | None, str | None, str | None]:
    return (state, iso(since), link, detail)


def stages_of(got: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    return {i["stage"]: (i["state"], i["since"], i["link"], i["detail"]) for i in got["stages"]}


#: (name, given, the states to check, the current stage)
CASES: list[tuple[str, dict[str, Any], dict[str, tuple[Any, ...]], str | None]] = [
    ("nothing", {},
     {"audit": st("na", detail="not read"), "build": st("pending"),
      "verify": st("pending"), "review": st("pending"),
      "preview": st("pending", detail="no preview record"), "ci": st("pending"),
      "merge": st("pending"), "release": st("pending", detail="no release record"),
      "live": st("pending", detail="no release record")}, "build"),
    ("open_run_is_build_pending", {"runs": [run(at=1)]},
     {"build": st("pending", 1, detail="run open")}, "build"),
    ("ended_run_is_plain_pending", {"runs": [run("completed", 1)]},
     {"build": st("pending")}, "build"),
    ("pr_passes_build", {"runs": [run(at=1)], "refs": [pr("open", 10)]},
     {"build": st("passed", 10, PR)}, "verify"),
    ("pr_not_read_yet_passes_build", {"refs": [pr(None, 10)]},
     {"build": st("passed", 10, PR)}, "verify"),
    ("closed_pr_is_no_build", {"refs": [pr("closed", 10)]}, {"build": st("pending")}, "build"),
    ("build_since_earliest_link_newest", {"refs": [pr("open", 10), pr("draft", 15, url=PR2)]},
     {"build": st("passed", 10, PR2)}, "verify"),
    # verify and review, by sub-agents and the review job.
    ("verifier_running", {"refs": [pr("open", 10)], "children": [sub("Verifier (Sonnet)", 5)]},
     {"verify": st("pending", 5, detail="running")}, "verify"),
    ("verifier_passed", {"refs": [pr("open", 10)],
                         "children": [sub("verifier", 5, "completed", ended=8)]},
     {"verify": st("passed", 8)}, "review"),
    ("verifier_failed", {"refs": [pr("open", 10)],
                         "children": [sub("verifier", 5, "failed", ended=9)]},
     {"verify": st("failed", 9)}, "verify"),
    ("verifier_newest_decides", {"refs": [pr("open", 10)],
                                 "children": [sub("verifier", 5, "failed", ended=6),
                                              sub("verifier", 7, "completed", ended=9)]},
     {"verify": st("passed", 9)}, "review"),
    ("reviewer_child_passed", {"children": [sub("diff-reviewer", 9, "completed", ended=12)]},
     {"review": st("passed", 12)}, "build"),
    ("review_job_failed", {"children": [job("review", 6, "failed", link=RV, ended=7)]},
     {"review": st("failed", 7, RV)}, "build"),
    ("preview_is_not_review", {"children": [sub("preview-capture", 4, "completed", ended=5)]},
     {"review": st("pending"), "verify": st("pending")}, "build"),
    ("unverified_is_not_verify", {"children": [sub("unverified-fix", 4, "completed", ended=5)]},
     {"verify": st("pending")}, "build"),
    ("abandoned_job_is_unknown", {"children": [job("ci_local", 4, "abandoned")]},
     {"ci": st("pending", 4, detail="unknown")}, "build"),
    # The current stage stops at preview, which nothing can pass on main.
    ("preview_holds_the_current_stage",
     {"refs": [pr("open", 10)],
      "children": [sub("verifier", 5, "completed", ended=6),
                   job("review", 7, "completed", link=RV, ended=8)]},
     {"verify": st("passed", 6), "review": st("passed", 8, RV),
      "preview": st("pending", detail="no preview record")}, "preview"),
    # ci.
    ("ci_running", {"children": [job("github_action", 12, link=CI)]},
     {"ci": st("pending", 12, CI, "running")}, "build"),
    ("ci_passed", {"children": [job("ci_local", 13, "completed", ended=15)]},
     {"ci": st("passed", 15)}, "build"),
    ("ci_failed", {"children": [job("github_action", 12, "failed", link=CI, ended=14)]},
     {"ci": st("failed", 14, CI)}, "build"),
    ("ci_newest_decides", {"children": [job("github_action", 12, "failed", link=CI, ended=13),
                                        job("github_action", 16, link=CI2)]},
     {"ci": st("pending", 16, CI2, "running")}, "build"),
    ("ci_tie_goes_to_later_end",
     {"children": [job("ci_local", 12, "completed", ended=20, cid="z"),
                   job("ci_local", 12, "failed", link=CI, ended=25, cid="a")]},
     {"ci": st("failed", 25, CI)}, "build"),
    ("ci_tie_then_highest_id",
     {"children": [job("ci_local", 12, "failed", link=CI, ended=20, cid="a"),
                   job("ci_local", 12, "completed", link=CI2, ended=20, cid="b")]},
     {"ci": st("passed", 20, CI2)}, "build"),
    # merge.
    ("merge_in_queue", {"refs": [pr("open", 10)], "children": [job("merge_queue", 20, link=MQ)]},
     {"merge": st("pending", 20, MQ, "in queue")}, "verify"),
    ("merge_queue_done_still_in_queue",
     {"children": [job("merge_queue", 20, "completed", link=MQ, ended=22)]},
     {"merge": st("pending", 22, MQ, "in queue")}, "build"),
    ("merge_queue_failed", {"children": [job("merge_queue", 20, "failed", link=MQ, ended=21)]},
     {"merge": st("failed", 21, MQ)}, "build"),
    ("merged_by_state", {"refs": [pr("merged", 10, merged=30)],
                         "children": [job("merge_queue", 20, "completed", link=MQ, ended=25)]},
     {"build": st("passed", 10, PR), "merge": st("passed", 30, PR)}, "verify"),
    ("merged_by_merged_at", {"refs": [pr("open", 10, merged=31)]},
     {"merge": st("passed", 31, PR)}, "verify"),
    # release and live.
    ("release_job_is_a_claim", {"refs": [pr("merged", 10, merged=30)],
                                "children": [job("release", 35, "completed", link=REL)]},
     {"release": st("pending", detail="no release record")}, "verify"),
    ("released_by_record", {"refs": [pr("merged", 10, merged=30)],
                            "releases": [{"pull_requests": [PR], "released_at": t(40),
                                          "live_at": None, "link": REL}]},
     {"release": st("passed", 40, REL), "live": st("pending")}, "verify"),
    ("live_by_record", {"refs": [pr("merged", 10, merged=30)],
                        "releases": [{"pull_requests": [PR], "released_at": t(40),
                                      "live_at": t(45), "link": REL}]},
     {"release": st("passed", 40, REL), "live": st("passed", 45, REL)}, "verify"),
    ("record_of_another_pr", {"refs": [pr("merged", 10, merged=30)],
                              "releases": [{"pull_requests": [PR2], "released_at": t(40),
                                            "live_at": t(45), "link": REL}]},
     {"release": st("pending", detail="no release record")}, "verify"),
]


@pytest.mark.parametrize(("name", "given", "states", "current"), CASES,
                         ids=[c[0] for c in CASES])
def test_the_stage_table(name: str, given: dict[str, Any], states: dict[str, Any],
                         current: str | None) -> None:
    got = ws.work_stage(**given)
    assert [i["stage"] for i in got["stages"]] == list(ws.STAGES), name
    assert all(tuple(i) == ws.STAGE_ITEM_KEYS for i in got["stages"]), name
    found = stages_of(got)
    for stage, expected in states.items():
        assert found[stage] == expected, (name, stage)
    assert got["stage"] == current, name
    now = found[current]
    assert (got["stage_since"], got["stage_link"]) == (now[1], now[2]), name
    assert got["waiting_on_person"] is False, name


def test_current_is_first_not_done() -> None:
    """``stage`` is the first stage whose state is not passed, waived or na,
    with the ``since`` and the ``link`` of that stage."""
    got = ws.work_stage(refs=[pr("merged", 10, merged=30)],
                        children=[sub("verifier", 5, "completed", ended=6),
                                  job("review", 7, "failed", link=RV, ended=8)])
    assert (got["stage"], got["stage_since"], got["stage_link"]) == ("review", iso(8), RV)


def test_waived_and_na_are_skipped() -> None:
    items = [{"stage": s, "state": state} for s, state in (
        ("audit", "na"), ("build", "passed"), ("verify", "waived"), ("review", "failed"))]
    assert ws.current_of(items)["stage"] == "review"
    assert ws.current_of([{"stage": "audit", "state": "na"},
                          {"stage": "build", "state": "waived"}]) is None


@pytest.mark.parametrize(("given", "since"), [
    ({"runs": [run("awaiting", 1, ask_at=t(7))]}, 7),
    ({"runs": [run(at=1, waits_on_member=True, last_activity_at=t(8))]}, 8),
    ({"runs": [run("awaiting", 1, ask_at=t(9)), run("awaiting", 2, ask_at=t(4))]}, 4),
], ids=["open_ask", "waits_on_member", "earliest_ask"])
def test_the_wait_is_a_flag_beside_the_stage(given: dict[str, Any], since: int) -> None:
    """A person wait never replaces the stage. It sets the flag, its start and
    the in-app link of the task, the link that the bell gives a question."""
    got = ws.work_stage(**given, refs=[pr("open", 10)], task_id="t-1")
    assert got["stage"] == "verify"
    assert got["waiting_on_person"] is True
    assert got["waiting_since"] == iso(since)
    assert got["waiting_link"] == "/projects?task=t-1"


def test_done_task_no_wait() -> None:
    got = ws.work_stage(runs=[run("awaiting", 1, ask_at=t(7))], category="done", task_id="t")
    assert (got["waiting_on_person"], got["waiting_since"], got["waiting_link"]) == (
        False, None, None)


def test_an_ended_awaiting_run_is_no_wait() -> None:
    got = ws.work_stage(runs=[run("completed", 1, ask_at=t(7))], task_id="t")
    assert got["waiting_on_person"] is False


def test_the_words_are_the_sw71_words() -> None:
    assert ws.STAGES == ("audit", "build", "verify", "review", "preview", "ci", "merge",
                         "release", "live")
    assert ws.STATES == ("pending", "passed", "failed", "waived", "na")
    assert sorted(ws.DONE_STATES) == ["na", "passed", "waived"]
    assert ws.STAGE_KEYS == ("stages", "stage", "stage_since", "stage_link",
                             "waiting_on_person", "waiting_since", "waiting_link")


def test_each_detail_is_a_fixed_word() -> None:
    """No agent text reaches a detail."""
    for _, given, _, _ in CASES:
        for item in ws.work_stage(**given)["stages"]:
            assert item["detail"] is None or item["detail"] in ws.DETAILS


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

    def __init__(self, task: str, refs: list[dict[str, Any]] | None = None) -> None:
        self.task = task
        self.refs = [pr("open", 10)] if refs is None else refs
        self.ran: list[str] = []

    async def execute(self, stmt: Any, params: dict[str, Any]) -> _FakeResult:
        from types import SimpleNamespace as NS

        sql = str(stmt)
        self.ran.append(sql)
        if sql == ws._RUNS_SQL:
            return _FakeResult([NS(**run("awaiting", 1, ask_at=t(3)), task_id=self.task)])
        if sql == ws._CHILDREN_SQL:
            return _FakeResult([NS(**sub("verifier", 5, "completed", ended=6),
                                   parent_run_id="r1")])
        if sql == ws._REFS_SQL:
            return _FakeResult([NS(**r, task_id=self.task) for r in self.refs])
        if sql == ws._CATEGORY_SQL:
            return _FakeResult([NS(id=self.task, category="todo")])
        raise AssertionError(sql)


def _run(coro: Any) -> Any:
    import asyncio

    return asyncio.run(coro)


def test_the_runs_flag_on_reads_runs_and_children(monkeypatch) -> None:
    monkeypatch.setattr(ws, "agent_runs_enabled", lambda: True)
    db = _FakeDB("t1")
    got = _run(ws.task_stages(db, ["t1"]))["t1"]
    assert ws._RUNS_SQL in db.ran and ws._CHILDREN_SQL in db.ran
    assert stages_of(got)["verify"][0] == "passed"
    assert got["stage"] == "review"
    assert got["waiting_on_person"] is True
    assert got["waiting_link"] == "/projects?task=t1"


def test_the_runs_flag_off_reads_no_run(monkeypatch) -> None:
    """With the runs flag off, the read sends no run or child statement. The
    references still pass ``build`` and ``merge``, and no state and no flag
    comes from a run. Mutation: drop the ``agent_runs_enabled()`` test."""
    monkeypatch.setattr(ws, "agent_runs_enabled", lambda: False)
    db = _FakeDB("t1", refs=[pr("merged", 10, merged=30)])
    got = _run(ws.task_stages(db, ["t1"]))["t1"]
    assert ws._RUNS_SQL not in db.ran and ws._CHILDREN_SQL not in db.ran
    found = stages_of(got)
    assert found["build"] == st("passed", 10, PR)
    assert found["merge"] == st("passed", 30, PR)
    assert found["verify"] == st("pending")
    assert got["waiting_on_person"] is False

    db = _FakeDB("t1", refs=[])
    got = _run(ws.task_stages(db, ["t1"]))["t1"]
    assert stages_of(got)["build"] == st("pending")


class _NoDB:
    """A session that refuses each statement."""

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        raise AssertionError(f"a statement ran: {stmt}")


def test_get_task_is_dark_while_the_map_flag_is_off(monkeypatch) -> None:
    """With ``AGENT_MAP_ORGS`` off for the org, ``attach_work_stage`` adds no
    key and sends no statement. Mutation: drop the flag test."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "agent_map_orgs", "")
    rows = [{"id": "t1"}]
    _run(ws.attach_work_stage(_NoDB(), rows, organization_id="org-1"))
    assert rows == [{"id": "t1"}]
    monkeypatch.setattr(get_settings(), "agent_map_orgs", "org-2")
    _run(ws.attach_work_stage(_NoDB(), rows, organization_id="org-1"))
    assert rows == [{"id": "t1"}]


def test_get_task_reads_the_stages_while_the_map_flag_is_on(monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "agent_map_orgs", "org-1")
    monkeypatch.setattr(ws, "agent_runs_enabled", lambda: True)
    db = _FakeDB("t1")
    rows = [{"id": "t1"}]
    _run(ws.attach_work_stage(db, rows, organization_id="org-1"))
    assert set(ws.STAGE_KEYS) <= set(rows[0])
    assert rows[0]["stage"] == "review" and ws._REFS_SQL in db.ran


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
    assert stages_of(got)["build"] == st("passed", 10, PR)


def test_no_release_record_exists_yet() -> None:
    """SW-72 (task 4251) has no store on main. The hook returns no record, so
    ``release`` and ``live`` stay pending. When SW-72 lands, this test changes
    with it."""
    assert _run(ws.release_records(None, ["t"])) == {}


def test_the_edge_copies_the_words_and_shapes_the_fields() -> None:
    """The edge holds a copy of the words (as for the job kinds), and shapes
    each field."""
    pytest.importorskip("agent_edge.tools", reason="agent_edge not installed")
    from agent_edge import tools

    assert tools.WORK_STAGES == ws.STAGES
    assert tools.WORK_STAGE_STATES == ws.STATES
    assert tools.WORK_STAGE_DETAILS == ws.DETAILS
    assert tools.WORK_STAGE_KEYS == ws.STAGE_KEYS
    assert tools.WORK_STAGE_ITEM_KEYS == ws.STAGE_ITEM_KEYS
    row = {"id": "6a0c6c1e-6f8e-4a51-9a52-2f3b1b2e9d10",
           **ws.work_stage(refs=[pr("open", 10)],
                           children=[job("github_action", 12, link=CI)],
                           runs=[run("awaiting", 1, ask_at=t(3))], task_id="x")}
    out = tools.work_stage(row)
    assert tuple(out) == tools.WORK_STAGE_KEYS
    assert [i["stage"] for i in out["stages"]] == list(ws.STAGES)
    assert out["stage"] == "verify" and out["waiting_on_person"] is True
    # The edge links the task itself and never passes the gateway's link on.
    assert out["waiting_link"] == tools.task_url(row["id"])
    ci = next(i for i in out["stages"] if i["stage"] == "ci")
    assert ci == {"stage": "ci", "state": "pending", "since": iso(12), "link": CI,
                  "detail": "running"}
    bad = tools.work_stage({"stage": "shipped!", "stage_link": "javascript:alert(1)",
                            "stages": [{"stage": "deploy", "state": "passed"},
                                       {"stage": "ci", "state": "green"},
                                       {"stage": "ci", "state": "passed", "detail": "hi",
                                        "link": "javascript:x"}],
                            "waiting_on_person": "yes"})
    assert bad["stage"] is None
    assert bad["stage_link"] == {"untrusted_text": "javascript:alert(1)"}
    assert bad["stages"] == [{"stage": "ci", "state": "passed", "since": None,
                              "link": {"untrusted_text": "javascript:x"}, "detail": None}]
    assert bad["waiting_on_person"] is False and bad["waiting_link"] is None
    assert tools.work_stage({}) == {**dict.fromkeys(tools.WORK_STAGE_KEYS), "stages": [],
                                    "waiting_on_person": False}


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
