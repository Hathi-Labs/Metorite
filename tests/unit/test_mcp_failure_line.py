"""CSY-13 (task 5299): the line of an MCP server that did not answer says when and what.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 and §8.2 row CSY-13.

1. The ``unreachable`` line names the time of THIS failure (HH:MM UTC) and the
   last chat tool call of the CSY-8 counter, and says that its outcome is unknown. The
   reason holds no kind of fault, so the line never says "timed out" and names
   no time budget: a refused connection gives the same words as a timeout.
2. The line carries the rule of this message: no cause for an earlier turn.
3. The flag off: ``_mcp_reasons`` gives nothing, and the line with no detail is
   the byte-identical CSY-5 line.

Mutation: drop the last-call part of ``unanswered_text`` → red. Mutation:
drop ``_note_unanswered`` from ``_mcp_reasons`` → red.
"""
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_skills import server_brief as sb

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from orchestrator import _maf_mcp, _tool_injection

FAILED = datetime(2026, 12, 5, 13, 53, 20, tzinfo=UTC)
#: The CSY-5 line of main, byte for byte.
CSY5_LINE = ("- Shaurrya App (shaurrya-app): This system did not answer in this message. "
             "Say so, and do not guess its data.")


def _line(detail: sb.Unanswered | None) -> str:
    return sb.reason_line("Shaurrya App", "shaurrya-app", "unreachable", detail)


def test_the_line_names_the_time_and_the_last_tool_call() -> None:
    last = datetime(2026, 12, 5, 13, 30, 5, tzinfo=UTC)
    assert _line(sb.Unanswered(FAILED, last)) == (
        "- Shaurrya App (shaurrya-app): Metorite could not reach this system at 13:53 UTC, "
        "in this message. Its last tool call from a chat was at 13:30 UTC on 2026-12-05. "
        "Metorite does not know whether that call worked. Say so, and do not guess its data. "
        "This failure is about this message only. Do not give it as the cause of an earlier "
        "message unless a tool result here shows that.")


def test_a_last_call_of_another_day_names_the_day() -> None:
    last = datetime(2026, 12, 4, 9, 7, tzinfo=UTC)
    text = _line(sb.Unanswered(FAILED, last))
    assert "Its last tool call from a chat was at 09:07 UTC on 2026-12-04." in text
    assert sb.CALL_OUTCOME_UNKNOWN in text


def test_the_line_never_says_answered_or_down() -> None:
    """The counter keeps tool calls of ANY outcome, and no connect. So no text may say
    that the server answered, or imply since when it was down. Mutation: "It last
    answered" → red."""
    for last in (datetime(2026, 12, 4, 9, 7, tzinfo=UTC), None):
        for known in (True, False):
            text = _line(sb.Unanswered(FAILED, last, known=known)).lower()
            assert "answered" not in text and "down since" not in text, text


def test_no_answer_on_record_says_so_and_guesses_nothing() -> None:
    text = _line(sb.Unanswered(FAILED, None))
    assert "Metorite has no tool call of it on record in the last 7 days." in text
    assert "last tool call from a chat was" not in text


def test_a_counter_that_cannot_be_read_says_so() -> None:
    text = _line(sb.Unanswered(FAILED, None, known=False))
    assert "Metorite cannot read when it last had a tool call from a chat." in text
    assert "on record" not in text and "was at" not in text


def test_the_rule_of_this_message_is_in_the_line() -> None:
    assert sb.THIS_TURN_RULE in _line(sb.Unanswered(FAILED, None))


def test_with_no_detail_the_line_is_the_csy5_line() -> None:
    assert _line(None) == CSY5_LINE
    # The other reasons never take the detail.
    detail = sb.Unanswered(FAILED, None)
    assert sb.reason_line("S", "s", "reconnect", detail) == sb.reason_line("S", "s", "reconnect")


class _Counter:
    """The tenant client of ``mcp_use``, in memory."""

    def __init__(self, values: dict[str, Any] | None = None, fail: bool = False) -> None:
        self.values = values or {}
        self.fail = fail
        self.reads = 0

    async def mget(self, keys: list[str]) -> list[Any]:
        self.reads += 1
        if self.fail:
            raise ConnectionError("down")
        return [self.values.get(k) for k in keys]


def _install(monkeypatch: pytest.MonkeyPatch, counter: _Counter, on: bool = True) -> None:
    from acb_common import mcp_use
    from acb_common.tenant_redis import TenantRedis

    monkeypatch.setattr(mcp_use, "_client", lambda: TenantRedis(counter))
    monkeypatch.setattr(_maf_mcp, "connected_systems_org_allowed", lambda o: on and o == "org-a")


async def _note(failures: dict[str, str]) -> str:
    out = await _tool_injection._mcp_reasons("org-a", [], [], failures, None, True)
    rows = [SimpleNamespace(name=n, label="Shaurrya App", description="") for n in failures]
    _tool_injection._note_mcp_briefs(rows, [], None, out)
    return sb.attached_block()


@pytest.fixture(autouse=True)
def _clean() -> Any:
    sb.set_attached(())
    yield
    sb.set_attached(())


async def test_the_run_reads_the_last_call_from_the_counter(monkeypatch) -> None:
    last = int(datetime(2026, 12, 4, 9, 7, tzinfo=UTC).timestamp())
    counter = _Counter({"cc:org-a:mcp-use-last:shaurrya-app": str(last)})
    _install(monkeypatch, counter)
    text = await _note({"shaurrya-app": "unreachable"})
    assert "Metorite could not reach this system at " in text
    assert "Its last tool call from a chat was at 09:07 UTC on 2026-12-04." in text
    assert counter.reads == 1


@pytest.mark.parametrize("fault", [
    TimeoutError(),
    ConnectionRefusedError(),
    OSError("Name or service not known"),
])
async def test_each_kind_of_connect_fault_gives_the_neutral_words(monkeypatch, fault) -> None:
    """A timeout, a refused connection and a DNS fault all reach the line as the one
    reason ``unreachable``, through the REAL ``_note_unreachable``. So no line may
    claim a timeout or a time budget. Mutation: put "within 10 s" back → red."""
    failures: dict[str, str] = {}
    _maf_mcp._note_unreachable("shaurrya-app", "x.example", fault, [], failures)
    assert failures == {"shaurrya-app": "unreachable"}
    _install(monkeypatch, _Counter())
    text = await _note(failures)
    assert "Metorite could not reach this system at " in text
    assert "within" not in text and "timed out" not in text
    assert f"{_maf_mcp.CONNECT_BUDGET_S:g} s" not in text


async def test_an_outbound_refusal_gives_the_neutral_words(monkeypatch) -> None:
    from gateway import outbound_guard

    failures: dict[str, str] = {}
    _maf_mcp._note_unreachable("shaurrya-app", "x.example",
                               outbound_guard.OutboundRefused("x.example", "blocked"), [], failures)
    _install(monkeypatch, _Counter())
    text = await _note(failures)
    assert "Metorite could not reach this system at " in text and "within" not in text


async def test_no_call_in_the_counter_says_no_record(monkeypatch) -> None:
    _install(monkeypatch, _Counter())
    assert sb.NO_CALL_KNOWN.format(days=7) in await _note({"shaurrya-app": "unreachable"})


async def test_a_counter_fault_never_blocks_and_says_unknown(monkeypatch) -> None:
    _install(monkeypatch, _Counter(fail=True))
    assert sb.CALL_UNKNOWN in await _note({"shaurrya-app": "unreachable"})


async def test_the_flag_off_reads_nothing_and_writes_no_line(monkeypatch) -> None:
    counter = _Counter()
    _install(monkeypatch, counter, on=False)
    assert await _note({"shaurrya-app": "unreachable"}) == ""
    assert counter.reads == 0


async def test_a_reconnect_reads_no_counter(monkeypatch) -> None:
    counter = _Counter()
    _install(monkeypatch, counter)
    text = await _note({"shaurrya-app": "reconnect"})
    assert sb.REASON_TEXT["reconnect"] in text and counter.reads == 0
