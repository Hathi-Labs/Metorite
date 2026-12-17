"""EMR-1 (task 4678): the chat's mail lines carry the thread state.

The R8 half is ``test_email_urgent_thread_state_r8.py``. This file holds the
formatters and the rules text, with no database.

* F1: ``find_urgent`` asks the route for open mail only (``unanswered``), and a
  query_inbox line names the state.
* F2: ``_important_one`` prints the stored status beside the reason.
* F3: the email rules say when a mail needs the member.
"""
from __future__ import annotations

import asyncio
import importlib.util
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from acb_skills import tool_packs as tp

_AGENT = (Path(__file__).resolve().parents[2]
          / "apps" / "agents" / "agent-email-assistant" / "agents.py")


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("ea_emr1", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _load()


def _row(mid: str, subject: str, **kw: Any) -> dict[str, Any]:
    return {"id": mid, "subject": subject, "account_id": "a1", "folder": "inbox",
            "from_address": {"name": "Asha", "email": "asha@x.test"},
            "received_at": "2026-11-30T05:00:00+00:00", "is_read": True, **kw}


def test_find_urgent_asks_for_open_mail_and_marks_the_state(monkeypatch) -> None:
    seen: list[dict[str, Any]] = []

    async def fake_get(path: str, params: dict[str, Any] | None = None) -> Any:
        seen.append(dict(params or {}))
        return {"total": 2, "emails": [
            _row("m1", "Invoice due ASAP", reply_status="NEEDS_REPLY"),
            _row("m2", "Deadline for the audit", reply_status="AWAITING"),
        ]}

    monkeypatch.setattr(agents, "_get", fake_get)
    out = asyncio.run(agents.find_priority(account_id="a1", kind="urgent"))
    assert seen[0]["unanswered"] == "true"
    assert "Invoice due ASAP [needs reply]" in out
    # An inbound mail with no later reply is never "awaiting their reply".
    audit = next(line for line in out.splitlines() if "audit" in line)
    assert "awaiting" not in audit


def test_a_mail_line_says_that_the_member_replied() -> None:
    assert agents._reply_state(
        _row("m", "s", reply_status="AWAITING", answered_later=True)) == "you replied after this"
    assert agents._reply_state(_row("m", "s", reply_status="DONE")) == "done"
    assert agents._reply_state(_row("m", "s", reply_status="FYI")) == "FYI, no reply needed"
    assert agents._reply_state(
        _row("m", "s", reply_status="AWAITING", folder="sent")) == "awaiting their reply"
    assert agents._reply_state(_row("m", "s")) == ""
    assert agents._reply_state(_row("m", "s", reply_status="NEEDS_REPLY", folder="sent")) == ""


def test_query_inbox_lines_show_the_state(monkeypatch) -> None:
    async def fake_get(path: str, params: dict[str, Any] | None = None) -> Any:
        return {"total": 1, "emails": [
            _row("m1", "Leave request", reply_status="AWAITING", answered_later=True)]}

    monkeypatch.setattr(agents, "_get", fake_get)
    out = asyncio.run(agents.query_inbox(account_id="a1", query="leave"))
    assert "[you replied after this]" in out, out


def test_the_important_list_prints_the_reply_status(monkeypatch) -> None:
    """F2. Mutation: ``_important_one`` drops ``reply_status``."""
    async def fake_get(path: str, params: dict[str, Any] | None = None) -> Any:
        assert path == "/email/priority"
        return {"emails": [
            {"message_id": "m1", "subject": "Quote", "from": "Asha",
             "reason": "unread", "reply_status": "DONE"},
            {"message_id": "m3", "subject": "Audit", "from": "Ravi",
             "reason": "unread", "reply_status": "AWAITING"},
            {"message_id": "m2", "subject": "Board order", "from": "Priya",
             "reason": "needs reply, unread", "reply_status": "NEEDS_REPLY"},
        ]}

    monkeypatch.setattr(agents, "_get", fake_get)
    out = asyncio.run(agents._important_one("a1"))
    assert "Quote — (unread; done)" in out, out
    # Each row is inbound, so AWAITING may be a wrong label: no "awaiting".
    assert "Audit — (unread)" in out, out
    # "needs reply" is in the reason already, and it is not said twice.
    assert "Board order — (needs reply, unread)" in out, out


def test_the_email_rules_say_when_a_mail_needs_the_member() -> None:
    """F3. Mutation: the rules lose the line."""
    rules = tp.rules_for("email")
    assert 'A mail needs the member only when its line says "needs reply"' in rules
    assert "read_thread shows no later reply of the member" in rules
    assert len(rules) < 3000


def test_find_urgent_has_a_window_and_names_it(monkeypatch) -> None:
    """Task 6176: the list reads 14 days, leaves out bulk senders, and says
    "read as urgent" with the window, never "flagged"."""
    seen: list[dict[str, Any]] = []

    async def fake_get(path: str, params: dict[str, Any] | None = None) -> Any:
        seen.append(dict(params or {}))
        return {"total": 1, "emails": [_row("m1", "Invoice due ASAP")]}

    monkeypatch.setattr(agents, "_get", fake_get)
    out = asyncio.run(agents.find_priority(account_id="a1", kind="urgent"))
    assert seen[0]["exclude_bulk"] == "true"
    since = datetime.fromisoformat(seen[0]["received_after"])
    assert abs((datetime.now(UTC) - since) - timedelta(days=14)) < timedelta(minutes=5)
    assert "1 mail from the last 14 days read as urgent" in out, out
    assert "flagged" not in out

    asyncio.run(agents.find_priority(account_id="a1", kind="urgent", days=30))
    since = datetime.fromisoformat(seen[1]["received_after"])
    assert abs((datetime.now(UTC) - since) - timedelta(days=30)) < timedelta(minutes=5)
    # The window is 1..90 days.
    asyncio.run(agents.find_priority(account_id="a1", kind="urgent", days=5000))
    since = datetime.fromisoformat(seen[2]["received_after"])
    assert abs((datetime.now(UTC) - since) - timedelta(days=90)) < timedelta(minutes=5)


def test_find_urgent_empty_answer_names_the_window(monkeypatch) -> None:
    async def fake_get(path: str, params: dict[str, Any] | None = None) -> Any:
        return {"total": 0, "emails": []}

    monkeypatch.setattr(agents, "_get", fake_get)
    out = asyncio.run(agents.find_urgent("a1", days=7))
    assert "last 7 days" in out, out
