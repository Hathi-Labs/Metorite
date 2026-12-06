"""The cap on a sub-agent answer keeps the start AND the end (2026-10-22).

The orchestrator relays a drafted email or document whole. The old cap was
8000 characters and kept only the head, so a long draft lost its sign-off
and the questions at its end, with no word on how much went.

CAPS-2 (task 5429): an answer above the spill size goes to the one spill
store under the PARENT's key (org, member, thread), and the parent gets the
preview and the footer. The parent reads the ref, and another owner gets
NOT_FOUND. With the spill not ``on``, or a parent that does not hold
``read_tool_result``, the cut stays at 24,000.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import shutil
from typing import Any

import pytest
from acb_common import bind_run_context, get_settings
from acb_common._log import run_context_scope
from acb_common.db import bind_tenant, release_tenant
from acb_skills import subagent_contract as sc
from acb_skills import tool_result_spill as trs
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from orchestrator import executor
from orchestrator.executor import (
    _SUB_AGENT_RESULT_CHARS_DEFAULT,
    _cap_sub_agent_result,
    _sub_agent_answer,
)

from tests.unit._native_maf_harness import load_agent_module
from tests.unit._subagent_harness import REPO_ROOT, WORKER_DIR, WireModel, completion

ORG = "org-subcap-a"
MEMBER = "ann@a.test"
THREAD = "thread-subcap"


def _draft(lines: int) -> str:
    body = "\n".join(f"line {i:05d} " + "x" * 40 for i in range(lines))
    return "Dear Asha,\n" + body + "\nCan you confirm by Friday?\nRegards, Ravi"


def test_short_answer_is_untouched():
    """Mutation: cut every answer. This answer then changes."""
    text = _draft(10)
    assert _cap_sub_agent_result(text, 24000) == text


def test_cut_keeps_head_and_tail_with_a_marker():
    """The end of a long draft survives the cut.

    Mutation: keep only ``text[:cap]`` (the old head-only cut). The sign-off
    and the question at the end then go, and this test fails.
    """
    text = _draft(2000)
    out = _cap_sub_agent_result(text, 6000)
    assert out.startswith("Dear Asha,")
    assert out.endswith("Regards, Ravi")
    assert "Can you confirm by Friday?" in out
    assert "[Sub-agent result cut:" in out
    assert len(out) <= 6000 + 200


def test_marker_names_the_characters_left_out():
    """Mutation: write a marker with no count. This test then fails."""
    text = "a" * 30000
    out = _cap_sub_agent_result(text, 9000)
    head, rest = out.split("\n\n[Sub-agent result cut: ", 1)
    marker, tail = rest.split("]\n\n", 1)
    left_out = int(marker.split(" ", 1)[0])
    assert left_out == len(text) - len(head) - len(tail)
    assert f"of {len(text)} characters" in marker


def test_default_holds_a_whole_draft():
    """Mutation: put the default back to 8000. This test then fails."""
    assert _SUB_AGENT_RESULT_CHARS_DEFAULT == 24_000
    src = inspect.getsource(executor._run_sub_agent_streaming)
    assert "str(_SUB_AGENT_RESULT_CHARS_DEFAULT)" in src
    assert "_sub_agent_answer(\n                raw_result, agent_name, _parent_spill_owner," in src
    # The parent's key is read on the parent's frame, before the sub-run
    # derives its own context.
    read = src.index("_spill_owner_key() if _run_holds_tool(_SPILL_READ_TOOL) else None")
    assert read < src.index("derive_artifact_context(\n        no_egress=_sub_no_egress")


# ── CAPS-2: the spill of a long answer, under the parent's key ──────────────


@pytest.fixture()
def spill_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "tool_result_spill", "on")
    trs.clear_store()
    yield
    trs.clear_store()


#: The run tools of a parent that holds the page reader (the orchestrator).
READER = frozenset({trs.READ_TOOL})


def _bind(org: str, member: str, thread: str, run_tools: frozenset[str] = READER) -> Any:
    token = bind_tenant(org)
    bind_run_context(user=member, thread_id=thread)
    bind_artifact_context(session_id=thread, member=member, run_tools=run_tools)
    return token


def _read(ref: str) -> str:
    return asyncio.run(trs.read_tool_result(ref))


def _ref_of(text: str) -> str:
    footer = text.rstrip().rsplit("\n", 1)[-1]
    assert footer.startswith("[Stored result tr_"), footer
    return footer.split()[2].rstrip(":")


def test_a_long_answer_spills_under_the_parent_key(spill_on):
    """The sub-run frame has its own thread. The answer goes under the key
    that the PARENT's frame gave, so only the parent reads the ref.

    Mutation: spill with the key of the frame (no *owner*). The parent then
    finds nothing, and this test fails."""
    raw = "line of the sub-agent answer\n" * 1500  # 43,500 chars, above 24,000
    with run_context_scope(), artifact_context_scope():
        token = _bind(ORG, MEMBER, THREAD)
        try:
            parent = trs.owner_key()
            assert parent == (ORG, MEMBER, THREAD)
            with run_context_scope(), artifact_context_scope():
                sub = _bind(ORG, "sub@a.test", "thread-of-the-sub-run")
                try:
                    out = _sub_agent_answer(raw, "drafts", parent, 100_000)
                    ref = _ref_of(out)
                    assert _read(ref) == trs.NOT_FOUND, "the sub-run's own key holds nothing"
                finally:
                    release_tenant(sub)
            assert len(out) < 24_000 and out.startswith("line of the sub-agent answer")
            page = _read(ref)
            assert page != trs.NOT_FOUND and "line of the sub-agent answer" in page
            for org, member, thread in [("org-subcap-b", MEMBER, THREAD),
                                        (ORG, "bob@a.test", THREAD),
                                        (ORG, MEMBER, "thread-other")]:
                other = _bind(org, member, thread)
                try:
                    assert _read(ref) == trs.NOT_FOUND
                finally:
                    release_tenant(other)
        finally:
            release_tenant(token)


@pytest.mark.parametrize("why", ["spill_off", "spill_shadow", "no_parent_key"])
def test_with_no_spill_the_cut_stays_at_24000(monkeypatch, spill_on, why):
    """The spill ``off`` or ``shadow`` (production today), or a parent with no
    key: the answer is cut at 24,000 with the head and the tail, so ten joined
    answers stay near 240,000 chars. Only a spilled answer is larger, and it
    lives behind the handle.

    Mutation: put the default back to 100,000. This test then fails."""
    if why != "no_parent_key":
        monkeypatch.setattr(get_settings(), "tool_result_spill", why.split("_")[1])
    parent = None if why == "no_parent_key" else (ORG, MEMBER, THREAD)
    whole = "w" * 20_000
    assert _sub_agent_answer(whole, "drafts", parent, _SUB_AGENT_RESULT_CHARS_DEFAULT) == whole
    long = "Dear Asha,\n" + "x" * 150_000 + "\nRegards, Ravi"
    out = _sub_agent_answer(long, "drafts", parent, _SUB_AGENT_RESULT_CHARS_DEFAULT)
    assert out.startswith("Dear Asha,") and out.endswith("Regards, Ravi")
    assert "[Sub-agent result cut:" in out and 23_000 < len(out) <= 24_200
    assert len(trs._STORE) == 0


def test_with_the_spill_on_a_long_answer_spills(spill_on):
    """``on`` and a parent that reads handles: the answer goes behind a handle."""
    out = _sub_agent_answer("y" * 150_000, "drafts", (ORG, MEMBER, THREAD),
                            _SUB_AGENT_RESULT_CHARS_DEFAULT)
    assert "[Stored result tr_" in out and len(out) < 24_000
    assert len(trs._STORE) == 1


def test_a_short_answer_never_spills(spill_on):
    text = "a short answer"
    assert _sub_agent_answer(text, "drafts", (ORG, MEMBER, THREAD), 100_000) == text
    assert len(trs._STORE) == 0


@pytest.mark.parametrize(("parent", "run_tools"), [
    ("orchestrator", READER),
    ("crm-assistant", frozenset({"call_agent", "search_company"})),
])
def test_a_real_sub_run_keeps_its_long_answer_for_the_parent(
        tmp_path, monkeypatch, spill_on, parent, run_tools):
    """``_run_sub_agent_streaming`` -> ``run_agent`` -> the real worker. Only
    the model wire and the loader are replaced. The worker answers 40,000
    chars. A parent that holds ``read_tool_result`` gets the preview, and
    reads the ref on its own frame. A specialist parent that does not hold it
    gets the answer cut at 24,000 and no handle, because it cannot read one.

    Mutation: drop the spill from the executor, or spill for every parent.
    Then one of the two cases fails."""
    import gateway.routes.agent as routes_agent
    import httpx

    monkeypatch.setenv("AGENT_PERMISSION_MODE", "approve_all")
    monkeypatch.setattr(get_settings(), "agents_clone_dir", str(tmp_path / "agents"))
    monkeypatch.setattr(get_settings(), "spawn_subagents_orgs", ORG)
    agent_dir = tmp_path / "agent-worker-copy"
    shutil.copytree(REPO_ROOT / WORKER_DIR, agent_dir,
                    ignore=shutil.ignore_patterns("__pycache__"))
    config = json.loads((agent_dir / "config.json").read_text(encoding="utf-8"))
    answer = "fact of the long answer\n" * 1700  # 40,800 chars

    async def _no_git(*_a: Any, **_k: Any) -> str:
        return ""

    for name in ("_detect_agent_commits", "_install_push_guard", "_settle_agent_push",
                 "_get_current_head"):
        monkeypatch.setattr(executor, name, _no_git)

    class _Loaded:
        agent_name = "worker"

        def __init__(self) -> None:
            self.agent_dir = agent_dir
            self.config = config

        def build_agents(self) -> list[Any]:
            agents = load_agent_module(WORKER_DIR).build_agents()
            oc = agents[0].client.client
            oc._client = httpx.AsyncClient(
                transport=httpx.MockTransport(WireModel([completion(text=answer)])),
                event_hooks=oc._client.event_hooks)
            return agents

        def cleanup(self) -> None:
            return None

    class _Ctx:
        def __enter__(self) -> _Loaded:
            return _Loaded()

        def __exit__(self, *_a: Any) -> bool:
            return False

    async def _load(*_a: Any, **_k: Any) -> _Ctx:
        return _Ctx()

    monkeypatch.setattr(executor, "_load_agent_off_loop", _load)
    monkeypatch.setattr(executor, "build_integrations", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(routes_agent, "_load_dynamic_agents", lambda: [])
    with run_context_scope(), artifact_context_scope():
        token = _bind(ORG, MEMBER, THREAD)
        try:
            bind_artifact_context(
                run_id="run-subcap", agent_name=parent, session_id=THREAD,
                workspace_root=str(tmp_path), no_egress=False, member=MEMBER,
                batch_thread=False, run_tools=run_tools,
            )
            sc.bind_job(sc.Job(number=1, job="Read.", tools=(), tier="fast"))
            text = asyncio.run(executor._run_sub_agent_streaming(
                "worker", "Read.", "child-run", None, model="tier-fast"))
            if trs.READ_TOOL not in run_tools:
                assert "[Stored result" not in text, "a handle the parent cannot read"
                assert "[Sub-agent result cut:" in text and len(text) <= 24_200
                assert len(trs._STORE) == 0
                return
            assert len(text) < 24_000, "the parent got the whole answer"
            ref = _ref_of(text)
            assert "fact of the long answer" in _read(ref)
            other = _bind("org-subcap-b", MEMBER, THREAD)
            try:
                assert _read(ref) == trs.NOT_FOUND
            finally:
                release_tenant(other)
        finally:
            release_tenant(token)


def test_run_tools_name_the_page_reader_only_where_the_agent_holds_it():
    """The parent's ``run_tools`` name ``read_tool_result`` when its agent
    holds it as an OWN tool (the orchestrator with the spill ``on``), so
    ``run_holds_tool`` answers on the parent's frame. A specialist that does
    not hold it gets no name, so it gets no handle.

    Mutation: drop the reader from ``_with_source_reads``. Then the
    orchestrator case fails."""
    from types import SimpleNamespace

    from orchestrator import _tool_injection as ti

    def call_agent() -> None: ...

    reader = SimpleNamespace(tools=[trs.read_tool_result, call_agent], _default_options={})
    specialist = SimpleNamespace(tools=[call_agent], _default_options={})
    assert trs.READ_TOOL in ti._with_source_reads(frozenset({"call_agent"}), [reader])
    assert trs.READ_TOOL not in ti._with_source_reads(frozenset({"call_agent"}), [specialist])
