"""Golden trajectory: an outside system is busy (task 6024).

Spec: ``project-docs/specs/api_connections.md`` §2.4a and
``chat_failure_modes.md`` §7 rule 8.

The run is the REAL ``run_agent_stream`` of a native agent, with the real MAF
loop, the real gate and the real ``api_read``. The model is scripted, so this
proves the path and never the choice. The wire of Zoho Books is a fake, and
the wait takes no time.

1. Zoho Books says 429 and then gives the data. The model reads the data after
   ONE tool call, and the member saw the line of the wait.
2. Zoho Books says 429 two times. The model reads what happened, what was
   tried and the next step. The step of the chat draws as failed, the
   ``mcp.call`` line says ``error``, and the run ends with no error.

Production, 2026-12-09: the model read "Say so, and do not guess its data.",
tried again at once, and gave up. The log line said ``ok``.
"""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from acb_common import get_settings
from acb_skills import egress
from gateway import outbound_guard
from orchestrator import executor

from tests.unit import _api_call_fakes as f
from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 — a fixture, used by name
    drive_native,
    text_turn,
    tool_turn,
)
from tests.unit.test_api_chat_tools import _authorizer, _chat_flag

ORG = "org-native-maf-probe"
WORDS = "For security reasons your organization has been blocked"


def _busy() -> outbound_guard.Answer:
    return outbound_guard.Answer(
        status_code=429, body=json.dumps({"code": 44, "message": WORDS}).encode(),
        headers=httpx.Headers({"Retry-After": "12"}))


def _ok() -> outbound_guard.Answer:
    return outbound_guard.Answer(status_code=200, body=f.books_page(1))


def _drive(monkeypatch: pytest.MonkeyPatch, answers: list[Any]) -> tuple[
        str, list[dict[str, Any]], list[dict[str, Any]], Any]:
    """The text that the model read, the events, the ``mcp.call`` lines and
    the wire of one turn."""
    rows, wire, _raw = f.hermetic(monkeypatch, wire=f.Wire(answer=answers))
    rows.put(ORG, f.credential())
    _chat_flag(monkeypatch, ORG)
    monkeypatch.setattr(get_settings(), "chat_progress_notice_orgs", "*", raising=False)
    authz = _authorizer()

    async def _authorizer_of_run(*_a: Any, **_k: Any) -> Any:
        return authz

    async def _clear(*_a: Any, **_k: Any) -> bool:
        return False

    monkeypatch.setattr(executor, "_integration_authorizer", _authorizer_of_run)
    # The eval job has no Redis. The gate reads an unknown session mark as
    # marked, so each read would ask a card (``egress.session_is_marked``).
    monkeypatch.setattr(egress, "session_is_marked", _clear)
    call = json.dumps({"connection": "zoho_books", "op": "list_invoices", "args": {}})
    model = ScriptedModel([tool_turn("api_read", call), text_turn("done")])
    cards: list[dict[str, Any]] = []

    def _reject(event: dict[str, Any]) -> None:
        # A read asks no card. If one shows, the run must not park on it.
        if event.get("type") == "CUSTOM" and event.get("name") == "confirmation_requested":
            cards.append(event)
            executor._pending_user_input[event["value"]["request_id"]].set_result(
                {"answer": "REJECT"})

    with structlog.testing.capture_logs() as logs:
        events, _agents = drive_native(
            "apis-config", "apps/agents/agent-apis-config", monkeypatch, model,
            thread_id="thread-6024", session_user=f.ADMIN, on_event=_reject)
    assert cards == [], "a member's read asked a card"
    results = [str(m.get("content")) for body in model.bodies
               for m in body.get("messages") or [] if m.get("role") == "tool"]
    assert len(model.bodies) == 2, "the model needed one more round"
    assert "RUN_ERROR" not in {e.get("type") for e in events}
    return results[-1], events, [e for e in logs if e["event"] == "mcp.call"], wire


def _lines(events: list[dict[str, Any]]) -> list[str]:
    return [e["value"]["text"] for e in events
            if e.get("type") == "CUSTOM" and e.get("name") == "progress"
            and (e.get("value") or {}).get("text")]


@pytest.mark.usefixtures("_a_tenant")
def test_a_busy_api_clears_and_the_model_gets_the_data(monkeypatch) -> None:
    text, events, (line,), wire = _drive(monkeypatch, [_busy(), _ok()])
    assert "invoice_id" in text and len(wire.sent) == 2
    assert line["outcome"] == "ok"
    assert _lines(events) == ["Zoho Books is busy. I wait 12 seconds and try again."]


@pytest.mark.usefixtures("_a_tenant")
def test_a_busy_api_that_stays_busy_gives_the_next_step(monkeypatch) -> None:
    text, _events, (line,), wire = _drive(monkeypatch, [_busy(), _busy()])
    assert len(wire.sent) == 2, "the platform sent a third request"
    assert text.startswith("Refused: Zoho Books is busy"), text
    assert "tried 2 times over 12 seconds" in text
    assert "Answer with each part that you have" in text
    assert "offer to try again in about 1 minute" in text
    assert WORDS not in text
    assert (line["kind"], line["outcome"], line["failure"], line["status"]) == (
        "api", "error", "busy", 429)
