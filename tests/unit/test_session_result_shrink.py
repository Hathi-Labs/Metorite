"""Task 7228: a stored chat keeps a large tool answer as its head and a handle.

MAF stores the text of each tool answer twice, and each later turn sent it
again. With ``CHAT_RESULT_SHRINK_ORGS`` on, the save of a turn keeps the first
lines and a handle. ``read_tool_result`` reads the rest.

| Row | Rule | Fence |
|---|---|---|
| S1 | 50 messages with 7 answers of 20,000 bytes stay under 100 KB | ``test_a_long_chat_stays_under_100_kb`` |
| S2 | The model reads every row again through the handle, in one frame | ``test_the_handle_gives_every_row_back`` |
| S3 | Another org, member or thread does not | ``test_another_owner_reads_nothing`` |
| S4 | A second save changes nothing, and it keeps no second copy | ``test_a_second_save_changes_nothing`` |
| S5 | Off, or with no read tool, the session stays whole | ``test_no_shrink_without_the_flag_or_the_reader`` |
| S6 | A short, failed, exempt or rich answer stays, and the run's messages do not change | ``test_the_answers_that_stay``, ``test_the_messages_of_the_run_do_not_change`` |
| S7 | An answer that the store holds keeps its ref | ``test_a_held_answer_keeps_its_ref`` |
"""
from __future__ import annotations

import importlib
import json
import re
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common import get_settings
from acb_skills import egress
from acb_skills import tool_result_spill as spill
from acb_skills.untrusted import UntrustedFrame
from agent_framework import AgentSession, Content, Message
from orchestrator import native_session_store as nss

#: The package gives the function of the same name, so take the module by its path.
wa = importlib.import_module("acb_skills.write_artifact")

OWNER = ("org-1", "ana@example.test", "chat-1")
REF = re.compile(r"\[Stored result (tr_[0-9a-f]{8}):")


def _rows(n: int = 0) -> str:
    """One framed connector answer of about 20,000 bytes, as the gate gives it."""
    lines, i = [], 0
    while sum(map(len, lines)) < 19_500:
        lines.append(json.dumps({"no": f"INV-{n}-{i:04d}", "name": f"Shop {i}", "amount": i * 1.5}))
        i += 1
    return UntrustedFrame.new().wrap("MCP RESULT", "\n".join(lines))


def _turn(messages: list[Message]) -> nss.SessionTurn:
    session = AgentSession()
    session.state[nss.HISTORY_SOURCE_ID] = {"messages": messages}
    return nss.SessionTurn(
        organization_id=OWNER[0], thread_id=OWNER[2], agent_name="orchestrator",
        outcome=nss.HIT, session=session, history=nss.SessionHistoryProvider(),
        fingerprint="f", save_digest="d")


def _ask(at: int, text: Any, tool: str = "erp_list_invoices", **kw: Any) -> list[Message]:
    call = f"call-{at}"
    return [
        Message("user", [f"Question {at}"]),
        Message("assistant", [Content.from_function_call(call, tool, arguments={"top": 200})]),
        Message("tool", [Content.from_function_result(call, result=text, **kw)]),
        Message("assistant", [f"Answer {at}: the total is {at}00."]),
    ]


@pytest.fixture(autouse=True)
def run(monkeypatch) -> dict[str, Any]:
    state: dict[str, Any] = {"owner": OWNER, "saved": []}

    async def _clear(*_a: Any, **_k: Any) -> bool:
        return False

    spill.clear_store()
    monkeypatch.setattr(spill, "_owner_key", lambda: state["owner"])
    monkeypatch.setattr(spill, "session_is_marked", _clear)
    monkeypatch.setattr(spill, "mark_untrusted_answer", _clear)
    monkeypatch.setattr(egress, "session_is_marked", _clear)
    monkeypatch.setattr(wa, "run_holds_tool", lambda name: name == spill.READ_TOOL)
    monkeypatch.setattr(get_settings(), "chat_result_shrink_orgs", "*", raising=False)
    monkeypatch.setattr(
        nss, "write_row", lambda _o, _t, _a, body, *_r: state["saved"].append(body) or True)
    yield state
    spill.clear_store()


async def _save(run: dict[str, Any], turn: nss.SessionTurn) -> str:
    assert await nss.finish_turn(turn, token_budget=500_000) == "saved"
    return run["saved"][-1]


def _chat() -> list[Message]:
    out: list[Message] = []
    for at in range(7):
        out += _ask(at, _rows(at))
    while len(out) < 50:
        out.append(Message("user" if len(out) % 2 == 0 else "assistant", ["Some words. " * 20]))
    return out


async def test_a_long_chat_stays_under_100_kb(run, monkeypatch):
    body = await _save(run, _turn(_chat()))
    size = len(body.encode("utf-8"))
    assert size < 100_000
    monkeypatch.setattr(get_settings(), "chat_result_shrink_orgs", "", raising=False)
    whole = len((await _save(run, _turn(_chat()))).encode("utf-8"))
    assert whole > 280_000  # the control: the text is stored twice
    # Each call keeps its answer.
    restored = nss._history(nss._restore(nss.StoredRow(json.loads(body), "d", "f")))
    assert len(restored) == 50
    assert len(nss._whole_calls(restored)) == 50


async def test_the_handle_gives_every_row_back(run):
    text = _rows()
    body = await _save(run, _turn(_ask(1, text)))
    [ref] = set(REF.findall(body))
    page = await spill.read_tool_result(ref)
    for line in text.splitlines()[1:-1]:
        assert line in page
    assert page.count("<<<") >= 2  # a new frame around the page
    stored = nss._history(nss._restore(nss.StoredRow(json.loads(body), "d", "f")))[2]
    head = stored.contents[0].result
    assert spill._open_frames(head) == []  # the cut frame is closed


@pytest.mark.parametrize("other", [
    ("org-2", OWNER[1], OWNER[2]), (OWNER[0], "bo@example.test", OWNER[2]),
    (OWNER[0], OWNER[1], "chat-2"), None])
async def test_another_owner_reads_nothing(run, other):
    [ref] = set(REF.findall(await _save(run, _turn(_ask(1, _rows())))))
    run["owner"] = other
    assert await spill.read_tool_result(ref) == spill.NOT_FOUND


async def test_a_second_save_changes_nothing(run):
    turn = _turn(_ask(1, _rows()))
    first = await _save(run, turn)
    held = len(spill._STORE)
    assert held == 1
    assert await _save(run, turn) == first
    assert len(spill._STORE) == held


async def test_no_shrink_without_the_flag_or_the_reader(run, monkeypatch):
    text = _rows()
    for flag, reader in (("", True), ("another-org", True), ("*", False)):
        monkeypatch.setattr(get_settings(), "chat_result_shrink_orgs", flag, raising=False)
        monkeypatch.setattr(wa, "run_holds_tool", lambda _n, r=reader: r)
        body = await _save(run, _turn(_ask(1, text)))
        assert not REF.search(body)
        assert not spill._STORE


async def test_the_answers_that_stay():
    big = "x" * 9_000
    image = Content.from_data(data=b"x" * 9_000, media_type="image/png")
    for text, tool, kw in (
        ("x" * spill.SHRINK_CHARS, "t", {}), (big, "ask_questions", {}),
        (big, "open_team_chat_file", {}), (big, "t", {"exception": "boom"}),
        ([Content.from_text(big), image], "t", {}),
    ):
        before = _ask(1, text, tool, **kw)
        after, changed = await nss.shrink_results(before)
        assert changed == 0
        assert after == before


async def test_the_messages_of_the_run_do_not_change():
    text = _rows()
    before = _ask(1, text)
    after, changed = await nss.shrink_results(before)
    assert changed == 1
    assert before[2].contents[0].result == text
    assert after[2].contents[0].call_id == before[2].contents[0].call_id
    assert len(after[2].contents[0].result) < 2_500


async def test_a_held_answer_keeps_its_ref():
    text = _rows()
    ref = spill._keep(OWNER, text, True, "t")
    assert ref is not None
    marked = text + "\n" + spill.COMPUTE_MARKER.format(ref=ref)
    for held in (marked, spill.preview(text, ref, 16_000)):
        short = await spill.shrink_stored(held, "t")
        assert short is not None
        assert REF.findall(short) == [ref]
        assert len(spill._STORE) == 1
