"""A reply memory that no draft reads says so (task 6913).

Spec: ``project-docs/specs/email_app_master_plan.md``, the dated block of
2026-12-27. Since task 6670 the drafter leaves out a DOMAIN memory of a free
mail host (``mailbox_identity.CONSUMER_DOMAINS``). The list of the Settings
tab and the chat tool ``list_patterns`` say so, and keep the row, so the
member can delete it.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

from gateway.routes.email.automation import assistant
from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS

from tests.unit._email_fakes import bind_db
from tests.unit.test_email_tool_consolidation import agents

#: (id, kind, scope_type, scope_value, applies)
_ROWS = (
    ("free", "FACT", "DOMAIN", "gmail.com", False),
    ("free-pref", "PREFERENCE", "DOMAIN", "rediffmail.com", False),
    ("company", "FACT", "DOMAIN", "acme.co.uk", True),
    ("sender", "FACT", "SENDER", "ann@gmail.com", True),
    ("topic", "FACT", "TOPIC", "gmail.com", True),
    ("global", "PREFERENCE", "GLOBAL", "", True),
)


async def _listed(monkeypatch) -> list[dict]:
    res = MagicMock()
    res.fetchall.return_value = [
        SimpleNamespace(id=i, pattern=f"Note {i}", weight=1, kind=k,
                        scope_type=s, scope_value=v)
        for i, k, s, v, _ in _ROWS
    ]
    db = AsyncMock()
    db.execute.return_value = res
    monkeypatch.setattr(assistant, "_tenant_session", bind_db(db))
    monkeypatch.setattr(assistant, "resolve_account_filter",
                        AsyncMock(return_value="acc"))
    monkeypatch.setattr(assistant, "_assert_account_owner", AsyncMock())
    got = await assistant.list_learned_patterns(
        account_id="acc", user=SimpleNamespace(email="me@x.com"))
    return got["patterns"]


async def test_the_route_marks_the_domain_memory_of_a_free_host(monkeypatch) -> None:
    assert {"gmail.com", "rediffmail.com"} <= CONSUMER_DOMAINS
    rows = await _listed(monkeypatch)
    # Every row stays on the list, and each row holds the field.
    assert {r["id"]: r["applies"] for r in rows} == {r[0]: r[4] for r in _ROWS}


async def test_list_patterns_says_that_drafts_do_not_use_it(monkeypatch) -> None:
    rows = await _listed(monkeypatch)
    monkeypatch.setattr(agents, "_get", AsyncMock(return_value={"patterns": rows}))
    out = await agents.list_patterns("acc", kind="draft")
    lines = {line.split()[1]: line for line in out.splitlines() if line.startswith("•")}
    assert lines["id=free"] == (
        "• id=free [gmail.com] Note free "
        "(Drafts do not use this, because gmail.com is a free mail service.)")
    assert lines["id=free-pref"] == (
        "• id=free-pref [rediffmail.com] Note free-pref "
        "(Drafts do not use this, because rediffmail.com is a free mail service. "
        "It can still shape your learned writing style.)")
    assert lines["id=company"] == "• id=company [acme.co.uk] Note company"
    assert lines["id=sender"] == "• id=sender [ann@gmail.com] Note sender"
    assert lines["id=global"] == "• id=global [GLOBAL] Note global"
