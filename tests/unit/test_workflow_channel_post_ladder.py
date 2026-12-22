"""CH-TEAM-2c — the climb of the step ``channel.post`` to Act and report (task 6009). Hermetic.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3
``CH-TEAM-2c``, D131.3, D131.5, D131.6 and D131.8. Code:
``team_channels/post_levels.py`` (the level, the cap and the pure choice),
``routes/workflows/channel_post.py`` (``level_grants``, ``set_back``,
``set_back_on_failure``, the level path of ``run_post``),
``routes/workflows/channel_post_level.py`` (the level route),
``routes/admin/team_channel_posts.py`` (the cap route), ``park.file_owner_report``
and ``service._execute_run`` (the run hook). Migration 785.

This file needs no database. The R8 half, with a real run, the fake mail
provider and a second org, is
``tests/unit/test_workflow_channel_post_ladder_r8.py``.

Done-when → test (the R8 file holds the rest):

| # | Here | R8 file |
|---|---|---|
| 1 | ``test_dw4_a_changed_channel_parks_and_sets_the_level_back`` | ``test_dw4_a_post_to_another_channel_parks_and_files_no_row`` |
| 2 | ``test_the_run_hook_adds_the_granted_gate_to_the_approvals`` | ``test_ac2_act_and_report_sends_with_no_park_and_reports`` |
| 3 | ``test_a_changed_text_ref_or_owner_changes_the_digest`` | ``test_ac3_*`` |
| 4 | ``test_a_cap_below_the_level_parks_and_keeps_the_level`` | ``test_ac4_*`` |
| 5 | ``test_ac5_*`` | ``test_ac5_*`` |
| 6 | ``test_ac6_the_claim_reads_the_level_again`` | ``test_ac6_a_down_move_between_the_gate_and_the_claim_stops_the_send`` |

**Mutations.** Each was run, and each turned the named test red. Then it was
reverted.

| # | Mutant | Red |
|---|---|---|
| L1 | ``post_levels.choose`` drops the channel compare | ``test_dw4_a_changed_channel_parks_and_sets_the_level_back`` (the R8 DW4 test stays green, because the digest binds the channel too) |
| L2 | ``post_levels.choose`` drops the cap check | ``test_a_cap_below_the_level_parks_and_keeps_the_level``, R8 ``test_ac4_a_lower_cap_parks_the_next_run`` |
| L3 | ``channel_post._claim_level`` drops ``confirm_grant`` | R8 ``test_ac6_a_down_move_between_the_gate_and_the_claim_stops_the_send`` |
| L4 | ``service._execute_run`` drops ``set_back_on_failure`` | ``test_the_run_hook_sets_back_after_a_failed_run``, R8 ``test_ac3_a_failed_run_sets_the_level_back`` |
| L5 | ``channel_post_level`` drops the owner check of an up-move | ``test_ac5_a_member_who_is_not_the_owner_cannot_move_up``, R8 ``test_ac5_a_member_who_is_not_the_owner_gets_403`` |
| L6 | ``channel_post_level._up_facts`` drops the cap check | R8 ``test_ac4_a_put_above_the_cap_answers_409`` |
| L7 | ``channel_post.level_grants`` passes ``post_only=True`` in place of ``gate_clears_only`` (review P1) | R8 ``test_p1_a_new_branch_under_the_gate_parks_and_sets_the_level_back`` (the run succeeded, and the request ran) |
| L8 | ``channel_post_level._up_facts`` drops the ``gate_clears_only`` refusal | R8 ``test_p1_an_up_move_with_a_step_beside_or_after_the_post_answers_409`` (both cases) |
| L9 | ``run_post`` files the report only for ``sent`` | R8 ``test_an_unsure_send_at_act_and_report_files_one_report`` |
| L10 | ``run_post`` drops the report of the cancel branch | R8 ``test_a_cancelled_send_at_act_and_report_files_one_report`` |
| E1 | ``run_post`` waits the report inline, under the old window of the rest of the budget less 10 s (CH-TEAM-2e) | ``test_e1_a_send_that_uses_the_budget_succeeds_and_files_one_report_after`` |
| E2 | ``_spawn_report`` drops the strong reference in ``_REPORT_TASKS`` | ``test_e3_the_report_task_is_held_until_it_ends`` |
| E3 | ``_spawn_report`` runs the report twice | ``test_e1_a_send_that_uses_the_budget_succeeds_and_files_one_report_after`` |
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.workflows import channel_post, service, unattended
from gateway.routes.workflows import channel_post_level as route
from gateway.routes.workflows.engine.graph import compile_graph, gate_clears_only
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from gateway.team_channels import post_levels

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_MIGRATIONS = _ROOT / "infra" / "postgres"

ORG = "0d4b8f5e-0000-4000-8000-0000000000f1"
CHANNEL = "6b2f1c3a-0000-4000-8000-0000000000f2"
OTHER = "6b2f1c3a-0000-4000-8000-0000000000f9"
TASK = "7c3e2d4b-0000-4000-8000-0000000000f3"
OWNER = "asha@ladder.test"
TEXT = "The weekly price list is out."


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _serialized(channel: str = CHANNEL, body: str = TEXT) -> dict:
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post", {"channel_id": channel, "text": body,
                                            "refs": [{"kind": "task", "id": TASK}]}),
             _node("done", "output", {"value": "end"})]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _digest(channel: str = CHANNEL, body: str = TEXT, refs: Any = None,
            reader: str = OWNER) -> str:
    return channel_post.post_digest(channel, body, refs or [("task", TASK)], reader)


def _stored(level: str = post_levels.ACT_AND_REPORT, channel: str = CHANNEL,
            digest: str | None = None) -> post_levels.Level:
    return post_levels.Level(node_id="post", channel_id=channel, level=level,
                             config_digest=digest or _digest(), version=1, set_by=OWNER,
                             set_at=None, reason="")


def _flags(monkeypatch: pytest.MonkeyPatch, org: str = ORG) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", org, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", org, raising=False)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=org))


def _user(email: str = OWNER, org: str = ORG, rights: tuple[str, ...] = ()) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:workflows", *rights]),
                       organization_id=org)


# ── The suite lists ────────────────────────────────────────────────────────


def test_the_r8_half_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_workflow_channel_post_ladder_r8.py" in r8_lists.must_run()


# ── The pure choice of the run ─────────────────────────────────────────────


def test_a_step_with_no_stored_level_or_at_ask_each_run_parks() -> None:
    for stored in (None, _stored(post_levels.ASK_EACH_RUN)):
        choice = post_levels.choose(stored, post_levels.ACT_AND_REPORT,
                                    channel_id=CHANNEL, digest=_digest(), post_only=True)
        assert choice == post_levels.Choice(False, None)


def test_act_and_report_with_the_stored_channel_and_digest_is_granted() -> None:
    choice = post_levels.choose(_stored(), post_levels.ACT_AND_REPORT,
                                channel_id=CHANNEL.upper(), digest=_digest(), post_only=True)
    assert choice == post_levels.Choice(True, None)


def test_dw4_a_changed_channel_parks_and_sets_the_level_back() -> None:
    """DW4: a post to a channel that is not the stored channel parks, also
    at Act and report. Mutant L1."""
    choice = post_levels.choose(_stored(digest=_digest(OTHER)), post_levels.ACT_AND_REPORT,
                                channel_id=OTHER, digest=_digest(OTHER), post_only=True)
    assert choice == post_levels.Choice(False, post_levels.CONFIG_CHANGED)


@pytest.mark.parametrize("digest", [None, "0" * 64])
def test_a_changed_or_broken_config_parks_and_sets_the_level_back(digest) -> None:
    choice = post_levels.choose(_stored(), post_levels.ACT_AND_REPORT,
                                channel_id=CHANNEL, digest=digest, post_only=True)
    assert choice == post_levels.Choice(False, post_levels.CONFIG_CHANGED)


def test_a_cap_below_the_level_parks_and_keeps_the_level() -> None:
    """Done-when 4: the cap parks the post. The level stays, so a raise of
    the cap opens it again. Mutant L2."""
    for cap in (post_levels.ASK_EACH_RUN, "", "other"):
        choice = post_levels.choose(_stored(), cap, channel_id=CHANNEL, digest=_digest(),
                                    post_only=True)
        assert choice == post_levels.Choice(False, None)


def test_a_changed_text_ref_or_owner_changes_the_digest() -> None:
    """Done-when 3: the stored digest binds the channel, the text, the refs
    and the owner. Each change gives another digest, so the run sets the
    level back (``config_changed``)."""
    base = _digest()
    assert _digest(body=TEXT + " Again.") != base
    assert _digest(refs=[("task", str(uuid.uuid4()))]) != base
    assert _digest(OTHER) != base
    assert _digest(reader="ben@ladder.test") != base


# ── The scope of a grant: the post and nothing else (review P1) ───────────

_HOOK = _node("hook", "tool", {"action": "http.request",
                               "args": {"method": "POST", "url": "https://example.test/x"}})


def _shaped(*edges: tuple[str, str]) -> dict:
    """A graph that publish accepts, with *edges* over the nodes ``start``,
    ``gate``, ``post``, ``done`` (an output) and ``hook`` (an
    ``http.request``)."""
    by_id = {n["id"]: n for n in (*_serialized_nodes(), _HOOK)}
    used = sorted({nid for edge in edges for nid in edge})
    return compile_graph({"nodes": [by_id[n] for n in used],
                          "edges": [{"id": f"{a}->{b}", "source": a, "target": b}
                                    for a, b in edges]})


def _serialized_nodes() -> list[dict]:
    return [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
            _node("post", "channel_post", {"channel_id": CHANNEL, "text": TEXT,
                                           "refs": [{"kind": "task", "id": TASK}]}),
            _node("done", "output", {"value": "end"})]


@pytest.mark.parametrize(("edges", "post_only"), [
    pytest.param((("start", "gate"), ("gate", "post"), ("post", "done")), True,
                 id="the-post-then-an-output"),
    pytest.param((("start", "gate"), ("gate", "post")), True, id="the-post-last"),
    pytest.param((("start", "gate"), ("gate", "post"), ("gate", "hook"), ("post", "done")),
                 False, id="a-request-beside-the-post"),
    pytest.param((("start", "gate"), ("gate", "post"), ("post", "hook")), False,
                 id="a-request-after-the-post"),
    pytest.param((("start", "gate"), ("gate", "post"), ("post", "done"), ("done", "hook")),
                 False, id="a-request-after-the-output"),
    pytest.param((("start", "gate"), ("gate", "post"), ("gate", "done")), False,
                 id="the-gate-has-two-edges"),
])
def test_a_grant_needs_a_gate_that_clears_the_post_only(edges, post_only: bool) -> None:
    """Review P1 (D131.3): a grant clears the gate, and each node below the
    gate runs. Publish accepts each shape here, so the rule of the grant
    must refuse a node beside the post or after it."""
    assert gate_clears_only(_shaped(*edges), "post") is post_only


def test_the_scope_rule_refuses_a_graph_with_no_gate() -> None:
    serialized = _serialized()
    serialized["connections"] = [c for c in serialized["connections"]
                                 if c.get("source") != "gate"]
    assert gate_clears_only(serialized, "post") is False
    assert gate_clears_only(_serialized(), "gate") is False


def test_a_wider_scope_parks_and_sets_the_level_back() -> None:
    """Review P1: the stored config is the same, but the scope is wider.
    The post parks, and the level goes back (``scope_changed``)."""
    choice = post_levels.choose(_stored(), post_levels.ACT_AND_REPORT,
                                channel_id=CHANNEL, digest=_digest(), post_only=False)
    assert choice == post_levels.Choice(False, post_levels.SCOPE_CHANGED)


def test_the_scope_rule_has_one_home_and_two_callers() -> None:
    """One pure rule, called by the up-move route and by the run."""
    def calls(rel: str) -> int:
        tree = ast.parse((_GATEWAY / rel).read_text(encoding="utf-8"))
        return sum(1 for n in ast.walk(tree) if isinstance(n, ast.Call)
                   and getattr(n.func, "id", getattr(n.func, "attr", "")) == "gate_clears_only")

    assert calls("routes/workflows/channel_post_level.py") == 1
    assert calls("routes/workflows/channel_post.py") == 1


def test_the_report_of_an_unsure_send_says_the_mail_may_have_gone() -> None:
    post = channel_post.pinned_post(_serialized(), "post")
    assert post is not None
    title = channel_post.report_unsure_title("Shop floor", post.text)
    assert title.startswith('May have posted to "Shop floor"') and TEXT in title
    detail = channel_post.report_sent_detail("Shop floor", post, unsure=True)
    assert "may have gone" in detail and "Channel: Shop floor" in detail and TEXT in detail
    assert "may have gone" not in channel_post.report_sent_detail("Shop floor", post)


@pytest.mark.parametrize(("value", "level"), [
    ({"level": "act_and_report"}, "act_and_report"),
    ('{"level": "act_and_report"}', "act_and_report"),
    ({"level": "ask_each_run"}, "ask_each_run"),
    ({}, "ask_each_run"), ({"level": "auto"}, "ask_each_run"), ([], "ask_each_run"),
    ("x", "ask_each_run"), (None, "ask_each_run"),
])
def test_a_cap_value_of_another_shape_reads_as_ask_each_run(value: Any, level: str) -> None:
    assert post_levels._cap_value(value) == level


def test_the_cap_allows_each_level_at_or_below_it() -> None:
    ask, act = post_levels.ASK_EACH_RUN, post_levels.ACT_AND_REPORT
    assert post_levels.cap_allows(act, act) and post_levels.cap_allows(act, ask)
    assert post_levels.cap_allows(ask, ask) and not post_levels.cap_allows(ask, act)
    assert not post_levels.cap_allows("other", ask)


def test_the_set_back_words_name_each_run_reason() -> None:
    assert set(channel_post._SET_BACK_WORDS) == {post_levels.RUN_FAILED,
                                                 post_levels.CONFIG_CHANGED,
                                                 post_levels.SCOPE_CHANGED}
    detail = channel_post.set_back_detail("Weekly post", "post", post_levels.RUN_FAILED)
    assert "(run_failed)" in detail and "Ask each run" in detail


# ── The step: a level grant stands in for the decision ──────────────────────


def _grant(node: str = "post", gate: str = "gate") -> channel_post.LevelGrant:
    return channel_post.LevelGrant(node_id=node, gate=gate, channel_id=CHANNEL,
                                   digest=_digest())


@pytest.mark.parametrize(("level", "code"), [
    (None, channel_post.NO_DECISION),
    (_grant(node="other"), channel_post.NO_DECISION),
    (_grant(gate="done"), channel_post.BAD_GATE),
])
def test_a_grant_for_another_node_or_gate_refuses_before_any_read(
    monkeypatch, level: Any, code: str,
) -> None:
    _flags(monkeypatch)
    seen: list[str] = []

    async def _owner(*_a: Any) -> tuple[str, str]:
        seen.append("owner")
        raise AssertionError("the owner was read")

    with pytest.raises(NodeExecutionError) as refused:
        asyncio.run(channel_post.run_post(
            organization_id=ORG, run_id=str(uuid.uuid4()), workflow_id=str(uuid.uuid4()),
            node_id="post", serialized=_serialized(), parked=None, test_run=False,
            owner_of=_owner, spent=set(),
            levels={level.node_id: level} if level is not None else None))
    assert f"({code})" in str(refused.value)
    assert seen == []


def test_a_grant_passes_the_precheck() -> None:
    assert channel_post._cleared_by("gate", None, _grant(), "post") == "level"
    parked = service.ParkedApproval(decision_id="d", pause_id="p", gate="gate")
    assert channel_post._cleared_by("gate", parked, _grant(), "post") == "parked"


def test_ac6_the_claim_reads_the_level_again() -> None:
    """Done-when 6 (structure): the claim at Act and report reads the level
    and the cap again inside the claim transaction, before ``claim_post``.
    The R8 file proves the stop. Mutant L3."""
    tree = ast.parse((_GATEWAY / "routes" / "workflows" / "channel_post.py")
                     .read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.AsyncFunctionDef) and n.name == "_claim_level")
    lines = {getattr(c.func, "attr", ""): c.lineno for c in ast.walk(fn)
             if isinstance(c, ast.Call)}
    assert "confirm_grant" in lines and "claim_post" in lines
    assert lines["confirm_grant"] < lines["claim_post"]
    sql = " ".join(post_levels._READ_SHARED_SQL.split())
    assert sql.endswith("FOR SHARE")
    assert " ".join(post_levels._CAP_READ_SHARED_SQL.split()).endswith("FOR SHARE")


# ── CH-TEAM-2e: the report at Act and report runs after the node ─────────


def _report_run(monkeypatch: pytest.MonkeyPatch, *, send_s: float = 0.0,
                report_s: float = 0.0, budget: float | None = None,
                fault: bool = False) -> tuple[Any, dict[str, Any]]:
    """``run_post`` at Act and report, with the claim and the send faked.
    The real ``_report_sent`` runs on a fake session. *send_s* is the time
    of the send, and *report_s* the time of the report session. With a
    *budget*, ``run_post`` runs under ``asyncio.wait_for``, as the runner
    runs a node. *fault* makes the report session raise.

    It records the detached report tasks just after the node returns, and
    then waits for them explicitly (30 s at most), so a slow box does not
    flake the test."""
    from gateway.routes.workflows import park
    from gateway.team_channels import store

    _flags(monkeypatch)
    seen: dict[str, Any] = {"opened": [], "filed": [], "bumped": [], "warned": []}

    async def _claim(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(may_send=True, post_id="post-1", reason="")

    async def _send(*_a: Any, **_k: Any) -> Any:
        await asyncio.sleep(send_s)
        return SimpleNamespace(sent=True, reason="", verdict=None)

    async def _owner(*_a: Any) -> tuple[str, str]:
        return "Weekly post", OWNER

    @contextlib.asynccontextmanager
    async def _session(org: str) -> Any:
        seen["opened"].append(org)
        if fault:
            raise RuntimeError("the database is down")
        await asyncio.sleep(report_s)
        yield SimpleNamespace()

    async def _channel(*_a: Any, **_k: Any) -> Any:
        return SimpleNamespace(title="Shop floor")

    async def _file(_db: Any, **kw: Any) -> str:
        seen["filed"].append(kw)
        return "task-1"

    async def _bump(_org: str, owner: str) -> None:
        seen["bumped"].append(owner)

    async def _claim_report(*_a: Any, **_k: Any) -> bool:
        return True  # CH-TEAM-2f: the run takes the claim of its report

    from gateway.team_channels import posts

    monkeypatch.setattr(posts, "claim_report", _claim_report)
    monkeypatch.setattr(channel_post, "_claim_level", _claim)
    monkeypatch.setattr(channel_post, "_send", _send)
    monkeypatch.setattr(channel_post, "_tenant_session", _session)
    monkeypatch.setattr(store, "resolve_channel", _channel)
    monkeypatch.setattr(park, "file_owner_report", _file)
    monkeypatch.setattr(park, "bump_owner_my_day", _bump)
    _spy_log(monkeypatch, seen)

    async def body() -> Any:
        node = channel_post.run_post(
            organization_id=ORG, run_id=str(uuid.uuid4()), workflow_id=str(uuid.uuid4()),
            node_id="post", serialized=_serialized(), parked=None, test_run=False,
            owner_of=_owner, spent=set(), levels={"post": _grant()})
        done = await (node if budget is None else asyncio.wait_for(node, budget))
        tasks = set(channel_post._REPORT_TASKS)
        seen["held"] = tasks
        seen["filed_at_return"] = len(seen["filed"])
        if tasks:
            await asyncio.wait(tasks, timeout=30)
        seen["held_after"] = set(channel_post._REPORT_TASKS)
        return done

    return asyncio.run(body()), seen


def _spy_log(monkeypatch: pytest.MonkeyPatch, seen: dict[str, Any]) -> None:
    real = channel_post._log

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            seen["warned"].append((event, kw))

        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

    monkeypatch.setattr(channel_post, "_log", _Log())


def test_e1_a_send_that_uses_the_budget_succeeds_and_files_one_report_after(
    monkeypatch,
) -> None:
    """CH-TEAM-2e done-when 7. The send uses 1 s of a node budget of 2 s,
    and the report takes 1.5 s. ``run_post`` returns ``sent`` at Act and
    report before the node timeout, so the run succeeds and no set-back
    follows. The report runs after the node and files ONE task (D131.3).
    Mutant E1 (the report waits inline) and mutant E3 (the report runs
    twice) go red here."""
    done, seen = _report_run(monkeypatch, send_s=1.0, report_s=1.5, budget=2.0)
    assert done["sent"] is True and done["level"] == post_levels.ACT_AND_REPORT
    assert seen["filed_at_return"] == 0, "the node waited for the report"
    [filed] = seen["filed"]
    assert filed["owner"] == OWNER and filed["title"].startswith('Posted to "Shop floor"')
    assert seen["opened"] == [ORG] and seen["bumped"] == [OWNER]
    assert seen["warned"] == []


def test_e2_a_fault_in_the_detached_report_raises_nothing_and_logs(monkeypatch) -> None:
    """The report session raises. The run still answers ``sent``, the task
    ends with no exception, it files nothing, and it logs the fault once.
    It does not run the report a second time."""
    done, seen = _report_run(monkeypatch, fault=True)
    assert done["sent"] is True
    [task] = seen["held"]
    assert task.done() and not task.cancelled() and task.exception() is None
    assert seen["opened"] == [ORG] and seen["filed"] == [] and seen["bumped"] == []
    assert [e for e, _ in seen["warned"]] == ["workflows.channel_post_report_failed"]


def test_e2_a_fault_outside_the_report_session_is_logged_too(monkeypatch) -> None:
    """A fault that ``_report_sent`` does not catch, or a cancel at
    shutdown, ends in ``_report_detached``. Neither raises, and each logs
    ``workflows.channel_post_report_failed``."""
    seen: dict[str, Any] = {"warned": []}
    _spy_log(monkeypatch, seen)
    facts = SimpleNamespace(run_id="run-1")
    post = channel_post.pinned_post(_serialized(), "post")

    async def _boom(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("the cache is down")

    async def _hang(*_a: Any, **_k: Any) -> None:
        await asyncio.sleep(30)

    async def body() -> list[Any]:
        monkeypatch.setattr(channel_post, "_report_sent", _boom)
        one = channel_post._spawn_report(facts, post, unsure=False)
        await asyncio.wait({one}, timeout=30)
        monkeypatch.setattr(channel_post, "_report_sent", _hang)
        two = channel_post._spawn_report(facts, post, unsure=True)
        await asyncio.sleep(0)
        two.cancel()
        await asyncio.wait({two}, timeout=30)
        return [one, two]

    for task in asyncio.run(body()):
        assert task.done() and task.exception() is None
    assert [(e, kw["error"]) for e, kw in seen["warned"]] == [
        ("workflows.channel_post_report_failed", "RuntimeError"),
        ("workflows.channel_post_report_failed", "CancelledError")]


def test_e3_the_report_task_is_held_until_it_ends(monkeypatch) -> None:
    """``_REPORT_TASKS`` holds a strong reference to the report task while
    it runs, so the garbage collector cannot drop it. It lets go when the
    task ends. Mutant E2 (no strong reference) goes red here."""
    done, seen = _report_run(monkeypatch, report_s=0.5)
    assert done["sent"] is True
    [task] = seen["held"]
    assert task.get_name().startswith(channel_post.REPORT_TASK_PREFIX)
    assert task.done() and task not in seen["held_after"]
    assert len(seen["filed"]) == 1


def test_a_report_with_the_budget_free_files_one_task(monkeypatch) -> None:
    """The control: with the budget free, the report files one task for the
    owner and bumps My Day, as before."""
    done, seen = _report_run(monkeypatch)
    assert done["sent"] is True
    [filed] = seen["filed"]
    assert filed["owner"] == OWNER and filed["title"].startswith('Posted to "Shop floor"')
    assert seen["bumped"] == [OWNER]


def test_the_offer_window_reads_the_node_budget_in_one_place() -> None:
    """CH-TEAM-2e: ``after_send_window`` gives the offer its window. Only
    ``channel_post.py`` reads the node budget. The report at Act and report
    has no window: it runs after the node."""
    from gateway.routes.workflows import channel_post_offer as offer

    for now in (0.0, 50.0, 85.0, 120.0):
        assert offer.offer_window(0.0, now=now) == channel_post.after_send_window(
            0.0, cap=offer.OFFER_TIMEOUT, margin=offer.OFFER_MARGIN, now=now)
    for name in ("channel_post.py", "channel_post_offer.py"):
        code = (_GATEWAY / "routes" / "workflows" / name).read_text(encoding="utf-8")
        assert code.count("NODE_TIMEOUTS.get(") == (1 if name == "channel_post.py" else 0)
    for gone in ("report_window", "REPORT_MIN", "_report_in_window"):
        assert not hasattr(channel_post, gone), gone


@pytest.mark.parametrize("over", [
    {"organization_id": None}, {"organization_id": ""}, {"test_run": True},
    {"serialized": {"blocks": []}},
])
def test_the_level_read_needs_an_org_a_real_run_and_a_post(monkeypatch, over: dict) -> None:
    _flags(monkeypatch)

    async def _owner(*_a: Any) -> tuple[str, str]:
        raise AssertionError("the owner was read")

    kw: dict[str, Any] = {"organization_id": ORG, "workflow_id": str(uuid.uuid4()),
                          "workflow_name": "w", "serialized": _serialized(), "parked": None,
                          "test_run": False, "owner_of": _owner}
    kw.update(over)
    assert asyncio.run(channel_post.level_grants(**kw)) == {}


def test_the_level_read_of_an_org_off_the_flag_reads_nothing(monkeypatch) -> None:
    _flags(monkeypatch, org="")

    async def _owner(*_a: Any) -> tuple[str, str]:
        raise AssertionError("the owner was read")

    assert asyncio.run(channel_post.level_grants(
        organization_id=ORG, workflow_id=str(uuid.uuid4()), workflow_name="w",
        serialized=_serialized(), parked=None, test_run=False, owner_of=_owner)) == {}


def test_a_fault_of_the_level_read_grants_nothing(monkeypatch) -> None:
    """Fail closed: a fault gives no grant, so the gate parks."""
    _flags(monkeypatch)

    async def _owner(*_a: Any) -> tuple[str, str]:
        raise RuntimeError("the database is gone")

    assert asyncio.run(channel_post.level_grants(
        organization_id=ORG, workflow_id=str(uuid.uuid4()), workflow_name="w",
        serialized=_serialized(), parked=None, test_run=False, owner_of=_owner)) == {}


# ── The run hook of ``_execute_run`` ────────────────────────────────────────


def _hooked_run(monkeypatch, *, grants: dict, status: str = "succeeded") -> dict[str, Any]:
    seen: dict[str, Any] = {"order": []}

    async def _grants(**kw: Any) -> dict:
        seen["grants_kw"] = kw
        return grants

    async def _set_back(**kw: Any) -> int:
        seen["order"].append("set_back")
        seen["set_back_kw"] = kw
        return 0

    async def _health(*_a: Any, **_k: Any) -> bool:
        seen["order"].append("health")
        return False

    async def _execute(serialized: Any, payload: Any, services: Any, **kw: Any) -> Any:
        seen["approvals"] = kw.get("resolved_approvals")
        return SimpleNamespace(status=status, error=None, state={}, node_results={},
                               outputs=[], paused_nodes=[], wait_until={})

    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(channel_post, "level_grants", _grants)
    monkeypatch.setattr(channel_post, "set_back_on_failure", _set_back)
    monkeypatch.setattr(service, "evaluate_automation_health", _health)
    monkeypatch.setattr(service, "execute_workflow", _execute)
    monkeypatch.setattr(service, "_finish_run", _nothing)
    monkeypatch.setattr(service, "_workflow_billing_member", _nothing)
    monkeypatch.setattr(service, "publish_workflow_activity", lambda *a, **k: None)
    asyncio.run(service._execute_run(
        run_id=str(uuid.uuid4()), workflow_id=str(uuid.uuid4()), workflow_name="w",
        serialized=_serialized(), trigger_payload={}, variables={}, started_by="scheduler",
        trigger_kind="schedule", organization_id=ORG, resolved_approvals={"other_gate"}))
    return seen


def test_the_run_hook_adds_the_granted_gate_to_the_approvals(monkeypatch) -> None:
    """Done-when 2 (wiring): the gate of a grant joins the approvals, so the
    engine does not park it. The org is the org of the run."""
    seen = _hooked_run(monkeypatch, grants={"post": _grant()})
    assert seen["approvals"] == {"other_gate", "gate"}
    assert seen["grants_kw"]["organization_id"] == ORG
    assert seen["grants_kw"]["owner_of"] is service._workflow_owner


def test_the_run_hook_with_no_grant_keeps_the_approvals(monkeypatch) -> None:
    seen = _hooked_run(monkeypatch, grants={})
    assert seen["approvals"] == {"other_gate"}


def test_the_run_hook_sets_back_after_a_failed_run(monkeypatch) -> None:
    """Done-when 3 (wiring): the set-back runs beside the health check, with
    the status of the run. Mutant L4."""
    seen = _hooked_run(monkeypatch, grants={}, status="failed")
    assert seen["order"] == ["set_back", "health"]
    assert seen["set_back_kw"]["status"] == "failed"
    assert seen["set_back_kw"]["organization_id"] == ORG


# ── The level route ─────────────────────────────────────────────────────────


class _Request:
    def __init__(self, body: Any) -> None:
        self.body = body

    async def json(self) -> Any:
        return self.body


def _no_session(monkeypatch) -> None:
    @contextlib.asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a session opened")
        yield None  # pragma: no cover

    monkeypatch.setattr(route, "_tenant_session", _session)


def _fake_session(monkeypatch, row: Any | None) -> dict[str, Any]:
    calls: dict[str, Any] = {"writes": []}

    @contextlib.asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> Any:
        yield SimpleNamespace()

    async def _lock(_db: Any, _wid: str) -> Any:
        if row is None:
            raise HTTPException(status_code=404, detail="Workflow not found")
        return row

    async def _read(*_a: Any, **_k: Any) -> Any:
        return None

    async def _write(*_a: Any, **_k: Any) -> Any:
        calls["writes"].append(_k)
        raise AssertionError("a level was written")

    monkeypatch.setattr(route, "_tenant_session", _session)
    monkeypatch.setattr(route, "_lock_workflow_or_404", _lock)
    monkeypatch.setattr(post_levels, "read_level", _read)
    monkeypatch.setattr(post_levels, "raise_level", _write)
    monkeypatch.setattr(channel_post, "set_back", _write)
    return calls


def _put(user: UserContext, body: Any, wid: str | None = None) -> Any:
    return asyncio.run(route.put_channel_post_level(
        wid or str(uuid.uuid4()), "post", _Request(body), user))


def test_ac5_an_org_off_the_flag_answers_404_first(monkeypatch) -> None:
    _flags(monkeypatch, org="")
    with pytest.raises(HTTPException) as refused:
        asyncio.run(route.require_channel_post_flag(_user()))
    assert refused.value.status_code == 404


@pytest.mark.parametrize("body", [
    {"level": "act_and_report", "owner_email": OWNER},
    {"level": "act_and_report", "organization_id": ORG},
    {"level": "auto"}, {}, [], "act_and_report",
])
def test_ac5_a_body_that_names_an_owner_or_another_key_answers_422(monkeypatch, body) -> None:
    _flags(monkeypatch)
    _no_session(monkeypatch)
    with pytest.raises(HTTPException) as refused:
        _put(_user(), body)
    assert refused.value.status_code == 422


def test_ac5_a_member_who_is_not_the_owner_cannot_move_up(monkeypatch) -> None:
    """Mutant L5. An admin cannot move the level up either."""
    _flags(monkeypatch)
    calls = _fake_session(monkeypatch, SimpleNamespace(owner_email=OWNER, name="w",
                                                       status="published", latest_version=1))
    for user in (_user("ben@ladder.test"),
                 _user("ben@ladder.test", rights=(route.ACCESS_MANAGE,))):
        with pytest.raises(HTTPException) as refused:
            _put(user, {"level": "act_and_report"})
        assert refused.value.status_code == 403
    assert calls["writes"] == []


def test_ac5_a_member_who_is_not_the_owner_or_an_admin_cannot_move_down(monkeypatch) -> None:
    _flags(monkeypatch)
    calls = _fake_session(monkeypatch, SimpleNamespace(owner_email=OWNER, name="w",
                                                       status="published", latest_version=1))
    with pytest.raises(HTTPException) as refused:
        _put(_user("ben@ladder.test"), {"level": "ask_each_run"})
    assert refused.value.status_code == 403
    assert calls["writes"] == []


def test_ac5_a_workflow_that_the_session_cannot_read_answers_404(monkeypatch) -> None:
    _flags(monkeypatch)
    _fake_session(monkeypatch, None)
    with pytest.raises(HTTPException) as refused:
        _put(_user(), {"level": "act_and_report"})
    assert refused.value.status_code == 404
    with pytest.raises(HTTPException) as bad:
        _put(_user(), {"level": "act_and_report"}, wid="not-a-uuid")
    assert bad.value.status_code == 404


def test_the_routes_are_dark_and_the_cap_route_needs_the_access_right() -> None:
    from gateway.routes.admin import team_channel_posts as admin_route
    from gateway.routes.admin._common import router as admin_router
    from gateway.routes.admin.team_channel_policy import (
        require_policy_admin,
        require_team_channels_flag,
    )
    from gateway.routes.workflows.core import router as wf_router

    found = [r for r in admin_router.routes
             if getattr(r, "path", "").endswith(admin_route._CAP_PATH)]
    assert {m for r in found for m in r.methods} == {"GET", "PUT"}
    for r in found:
        deps = [d.call for d in r.dependant.dependencies]
        assert deps[0] is require_team_channels_flag, "the flag is the first dependency"
        assert require_policy_admin in deps
    with pytest.raises(Exception):  # noqa: B017 - pydantic raises its own error
        admin_route.CapIn.model_validate({"level": "act_and_report", "organization_id": ORG})
    level_routes = [r for r in wf_router.routes
                    if getattr(r, "path", "") == "/workflows" + route._PATH]
    assert {m for r in level_routes for m in r.methods} == {"GET", "PUT"}
    for r in level_routes:
        assert route.require_channel_post_flag in [d.call for d in r.dependant.dependencies]


# ── The source scans ───────────────────────────────────────────────────────


def _names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            out.update(a.name.rsplit(".", 1)[-1] for a in node.names)
    return out


def test_post_levels_is_the_one_writer_of_the_level_and_the_one_namer_of_the_cap() -> None:
    """Mutation: write ``workflow_channel_post_levels`` or name the cap key in
    another module -> red."""
    writers, namers = set(), set()
    for path in sorted(_GATEWAY.rglob("*.py")):
        code = path.read_text(encoding="utf-8")
        rel = path.relative_to(_GATEWAY).as_posix()
        flat = " ".join(code.split()).upper()
        if any(w in flat for w in ("INSERT INTO WORKFLOW_CHANNEL_POST_LEVELS",
                                   "UPDATE WORKFLOW_CHANNEL_POST_LEVELS",
                                   "DELETE FROM WORKFLOW_CHANNEL_POST_LEVELS")):
            writers.add(rel)
        if "team_channel_posts_level_cap" in code:
            namers.add(rel)
    assert writers == {"team_channels/post_levels.py"}
    assert namers == {"team_channels/post_levels.py"}


def test_only_the_routes_and_the_run_move_a_level() -> None:
    """``set_cap`` has one caller, the admin route. ``raise_level`` has one
    caller, the level route. ``post_levels.set_back`` has one caller,
    ``channel_post.set_back``, which the route and the run share."""
    def callers(name: str) -> set[str]:
        return {p.relative_to(_GATEWAY).as_posix() for p in sorted(_GATEWAY.rglob("*.py"))
                if name in _names(p)} - {"team_channels/post_levels.py"}

    assert callers("set_cap") == {"routes/admin/team_channel_posts.py"}
    assert callers("raise_level") == {"routes/workflows/channel_post_level.py"}
    assert callers("confirm_grant") == {"routes/workflows/channel_post.py"}


def test_the_level_files_name_no_broker_write_and_no_session_access() -> None:
    for path in (_GATEWAY / "team_channels" / "post_levels.py",
                 _GATEWAY / "routes" / "workflows" / "channel_post_level.py"):
        used = _names(path)
        for word in ("_broker_write", "broker_write", "resolve_session_access", "propose",
                     "submit", "create_task_in", "bind_tenant"):
            assert word not in used, (path.name, word)


def test_the_migration_holds_the_level_shape() -> None:
    """R5 and R6: found by CONTENT, so a renumber at merge keeps it."""
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if "CREATE TABLE IF NOT EXISTS workflow_channel_post_levels"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    sql = " ".join(found[0].read_text(encoding="utf-8").split())
    assert "ALTER TABLE workflow_channel_post_levels FORCE ROW LEVEL SECURITY" in sql
    assert "PRIMARY KEY (organization_id, workflow_id, node_id)" in sql
    assert "REFERENCES workflows (id) ON DELETE CASCADE" in sql
    assert "CHECK (level IN ('ask_each_run', 'act_and_report'))" in sql
    assert "ALTER TABLE team_channel_posts ALTER COLUMN decision_id DROP NOT NULL" in sql
    assert "ADD COLUMN IF NOT EXISTS level TEXT NOT NULL DEFAULT 'ask_each_run'" in sql
    assert "CHECK (decision_id IS NOT NULL OR level = 'act_and_report') NOT VALID" in sql
    assert "VALIDATE CONSTRAINT team_channel_posts_decision_or_level" in sql
    assert "TIMESTAMPTZ NULL" not in sql
    # The number of the file is above the number of the ledger table (784).
    ledger = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
              if "CREATE TABLE IF NOT EXISTS team_channel_posts"
              in p.read_text(encoding="utf-8")]
    assert int(found[0].name.split("_", 1)[0]) > int(ledger[0].name.split("_", 1)[0])
