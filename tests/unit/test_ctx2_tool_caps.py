"""CTX-2 (task 5890, owner 2026-12-10): the caps that 128K models set are raised
for 1M windows. One tool result stays at 56,000 characters or less, below the
spill size of 60,000.

Fence: this file pins each raised number and the three behaviours that matter:
the app chat sends the NEWEST 200 messages, a long history page is trimmed to
fit, and a long task read ends with a cut mark.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WHOLE = 56_000


def test_the_spill_numbers() -> None:
    from acb_common.settings import Settings
    from acb_skills import tool_result_spill as trs

    fields = Settings.model_fields
    assert fields["tool_result_spill_chars"].default == 60_000
    assert fields["tool_result_preview_chars"].default == 16_000
    assert trs.PAGE_CHARS == 48_000
    assert trs.PAGE_CHARS < WHOLE < fields["tool_result_spill_chars"].default


def test_the_file_and_web_and_knowledge_pages() -> None:
    from acb_skills import attachment_tools, knowledge_tools, web_search_providers, web_tools

    assert attachment_tools.MAX_OUTPUT_CHARS == 48_000
    assert knowledge_tools.MAX_CHARS == 48_000
    assert web_tools.DEFAULT_CHARS == 40_000
    assert web_search_providers.SNIPPET_CHARS == 1_000


def test_the_notes_numbers() -> None:
    from acb_skills import notes_read_tools as n

    assert (n.SEGMENT_ROWS, n.SEGMENT_MAX, n.MAX_LONG_CHARS) == (400, 1000, 40_000)
    assert n.MAX_RESULT_CHARS == WHOLE


def test_a_long_meeting_read_fits_whole() -> None:
    from acb_skills import notes_read_tools as n

    segments = [{"idx": i, "start_s": i, "end_s": i + 1, "speaker_label": "A",
                 "text": "word " * 60} for i in range(1000)]
    data = {"id": "m", "summary_md": "s" * 50_000, "scratch_notes": "n" * 50_000,
            "segments": segments}

    async def fake_read(mid_raw, template, *a, **k):
        reply = type("R", (), {"data": data})()
        return "00000000-0000-0000-0000-000000000001", reply

    async def no_mark() -> None:
        return None

    real_read, real_mark = n._read_meeting, n._mark_read
    n._read_meeting, n._mark_read = fake_read, no_mark
    try:
        out = asyncio.run(n.notes_meeting("m", 0, 1000))
    finally:
        n._read_meeting, n._mark_read = real_read, real_mark
    assert out["ok"] and len(json.dumps(out, ensure_ascii=False)) <= WHOLE
    assert 0 < out["transcript_shown"] < 1000
    assert "segments_offset=" in out["transcript_page"]


def test_the_task_read_cuts_with_a_mark() -> None:
    from skill_projects import reads

    assert (reads.DESCRIPTION_CHARS, reads.COMMENT_CHARS, reads.RESULT_MAX) == (
        20_000, 4_000, WHOLE)
    short = ["a" * 100, "b" * 100]
    assert reads._whole(short) == "\n".join(short)
    items = ["head"] + [f"- row {i} " + "x" * 3_000 for i in range(30)]
    cut = reads._whole(items)
    assert len(cut) <= WHOLE and cut.splitlines()[-1].startswith("[cut:")
    kept = cut.splitlines()[:-1]
    assert kept[0] == "head" and kept == items[: len(kept)]  # whole items, from the front


def test_the_my_tasks_comment_is_4000() -> None:
    src = (ROOT / "apps/skills/skill-my-tasks/skill_my_tasks/core.py").read_text(encoding="utf-8")
    assert "_data(str(c.get('body', ''))[:4000])" in src


def test_the_crm_answer_stays_whole() -> None:
    from acb_skills import crm_tools

    assert crm_tools.answer_chars() == WHOLE


def test_the_dataset_answer_numbers() -> None:
    from orchestrator import data_tools

    assert data_tools.MAX_ANSWER_BYTES == WHOLE
    assert data_tools.MAX_VALUE_CHARS == 2_000


def test_the_sub_agent_cap() -> None:
    from orchestrator import executor

    assert executor._SUB_AGENT_RESULT_CHARS_DEFAULT == 60_000


def test_the_retrieval_numbers() -> None:
    from gateway.kb_index import query
    from gateway.retrieval import company, sources

    assert query.TEXT_CHARS == sources.SNIPPET_CHARS == 2_000
    assert (company.DEFAULT_K, company.MAX_K) == (10, 10)


def test_the_studio_app_read_limit() -> None:
    from acb_skills import studio_tools

    assert studio_tools.MAX_APP_READ_CHARS == WHOLE


def test_the_app_chat_sends_the_newest_200_messages() -> None:
    from gateway.routes.apps import runtime

    body = runtime.AiCompleteRequest(
        messages=[{"role": "user", "content": f"m{i}"} for i in range(300)])
    sent = runtime._build_messages(body)
    assert runtime.MAX_CHAT_MESSAGES == 200 and len(sent) == 200
    assert sent[0]["content"] == "m100" and sent[-1]["content"] == "m299"
    # A system message stays, and the cut starts on a user message.
    turns = [{"role": "system", "content": "rules"}]
    for i in range(301):
        turns.append({"role": "user" if i % 2 == 0 else "assistant", "content": f"t{i}"})
    sent = runtime._build_messages(runtime.AiCompleteRequest(messages=turns))
    assert sent[0] == {"role": "system", "content": "rules"}
    assert sent[1]["role"] == "user" and sent[-1]["content"] == "t300"
    assert len(sent) <= 201
    few = runtime._build_messages(runtime.AiCompleteRequest(
        messages=[{"role": "user", "content": "only"}]))
    assert [m["content"] for m in few] == ["only"]


def test_the_history_numbers() -> None:
    from acb_skills import history_tools

    assert (history_tools._MAX_LIMIT, history_tools._CONTENT_CAP) == (50, 2000)
    assert history_tools._RESULT_MAX == WHOLE
    # The trim itself is fenced in test_read_tool_paging.py.


def test_the_module_copilot_reads_the_modules_real_maximum() -> None:
    src = (ROOT / "apps/services/gateway/gateway/routes/workflows/modules.py").read_text(
        encoding="utf-8")
    assert src.count("[:20_480]") == 1 and src.count("content[:8000]") == 1


def test_the_brain_dump_and_memory_limits() -> None:
    ai = (ROOT / "apps/services/gateway/gateway/routes/tasks/ai.py").read_text(encoding="utf-8")
    assert "text_.strip()[:40_000]" in ai
    mem = (ROOT / "packages/acb_memory/acb_memory/mem0_client.py").read_text(encoding="utf-8")
    assert "query: str, limit: int = 8)" in mem


def test_a_company_answer_is_bounded_by_whole_lines() -> None:
    from acb_skills import company_search_tools as cs

    hits = [{"app": "email", "kind": "email", "id": f"e{i}", "title": f"Mail {i}",
             "hint": "Email", "snippet": "w" * 2000, "href": f"/email?email=e{i}"}
            for i in range(60)]
    out = cs.format_answer({"hits": hits})
    assert len(out) <= cs.ANSWER_MAX == WHOLE
    assert out.splitlines()[-1].startswith("[cut:")
    assert 'full_id: email:e0' in out
    # No hit is cut in half: each full_id line keeps its closing quote.
    assert all(line.endswith('"') for line in out.splitlines() if "full_id:" in line)


def test_a_crm_timeline_drops_whole_entries_and_says_where_to_go_on(monkeypatch) -> None:
    import importlib.util

    path = ROOT / "apps/agents/agent-crm/agents.py"
    spec = importlib.util.spec_from_file_location("ctx2_crm_agents", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    entries = [{"kind": "activity", "at": f"2026-01-{(i % 28) + 1:02d}",
                "activity": {"id": f"a{i}", "type": "note", "subject": f"n{i}",
                             "body": "z" * 5000, "created_by": "a@b.test"}}
               for i in range(40)]

    async def fake_get(path, params=None):
        return {"entries": entries, "has_more": False}

    monkeypatch.setattr(mod, "_get", fake_get)
    monkeypatch.setattr(mod, "_record_uuid", lambda r: r)
    out = asyncio.run(mod.get_timeline("deal", "00000000-0000-0000-0000-000000000001", limit=40))
    assert len(out) <= WHOLE
    shown = sum(1 for line in out.splitlines() if line.startswith("• "))
    assert 0 < shown < 40
    assert f"({shown} entries" in out.splitlines()[0]
    assert f"offset={shown}" in out.splitlines()[-1]
    assert all(len(line) > 4000 for line in out.splitlines() if line.startswith("• "))


def test_a_meeting_with_long_texts_still_returns_segments() -> None:
    from acb_skills import notes_read_tools as n

    segments = [{"idx": i, "start_s": i, "end_s": i + 1, "speaker_label": "A",
                 "text": "word " * 20} for i in range(1000)]
    data = {"id": "m", "summary_md": "s" * 30_000, "scratch_notes": "n" * 30_000,
            "segments": segments}

    async def fake_read(mid_raw, template, *a, **k):
        return "00000000-0000-0000-0000-000000000001", type("R", (), {"data": data})()

    async def no_mark() -> None:
        return None

    real_read, real_mark = n._read_meeting, n._mark_read
    n._read_meeting, n._mark_read = fake_read, no_mark
    try:
        out = asyncio.run(n.notes_meeting("m", 0, 1000))
    finally:
        n._read_meeting, n._mark_read = real_read, real_mark
    assert len(json.dumps(out, ensure_ascii=False)) <= WHOLE
    assert out["transcript_shown"] >= 100


def test_the_join_of_delegated_answers_is_capped() -> None:
    from acb_skills import agent_tools

    parts = [f"[a{i}]\n" + "x" * 60_000 for i in range(5)]
    joined = "\n\n".join(agent_tools._cap_join(parts))
    assert len(joined) <= agent_tools.JOIN_MAX_CHARS + 2_000
    assert all(f"[a{i}]" in joined for i in range(5))
    assert agent_tools._cap_join(["short"]) == ["short"]


def test_a_company_cut_falls_between_hits_and_keeps_the_not_searched_line() -> None:
    from acb_skills import company_search_tools as cs

    hits = [{"app": "email", "kind": "email", "id": f"e{i}", "title": f"Mail {i}",
             "hint": "Email", "snippet": "w" * 2000, "href": "/x"} for i in range(60)]
    out = cs.format_answer({"hits": hits, "skipped": ["people"]})
    lines = out.splitlines()
    assert len(out) <= WHOLE and lines[-1].startswith("Not searched")
    for i, line in enumerate(lines):
        if line.startswith("- «"):
            assert "full_id:" in lines[i + 1]


def test_the_cut_task_read_header_counts_the_rows_shown() -> None:
    from skill_projects import reads

    items = ["head", "Timeline (latest 12 of 12):"] + [f"- row {i} " + "x" * 9_000 for i in range(12)]
    out = reads._whole(items)
    shown = sum(1 for line in out.splitlines() if line.startswith("- row"))
    assert 0 < shown < 12 and f"Timeline (latest {shown} of 12):" in out
