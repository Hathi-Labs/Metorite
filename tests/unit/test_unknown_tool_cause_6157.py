"""Task 6157, part 2: why "This step did not run, because its tool was not ready
in this chat" showed in production, 2026-12-03 to 2026-12-09.

The member reads ``unknown_tool.MEMBER_LINE`` when the model calls a tool name
that the run does not hold. The journal of production names two causes for
five of the six steps. The journal does not reach 2026-12-03, so the sixth
(``bulk_update``) has no evidence.

1. **A server held back after mail** (4 steps, 2026-12-05 and 2026-12-07).
   The chat had read mail from outside senders, so the run held back its MCP
   servers (``mcp.untrusted_pack_skipped``, then ``unknown_tool.answered
   withheld=untrusted_mail``). The model still called a tool of the server,
   because the name was in the chat history. PERM-1 (task 5527,
   ``PERM_READ_GRANT_ORGS``) kept the read tools of a watched member's run. The
   journal shows ``mcp.untrusted_pack_reads_only`` from 2026-12-08 and no
   skip. Task 6023 keeps the whole server (``mcp.untrusted_pack_attached``
   from 2026-12-11). Fences: ``tests/unit/test_perm_read_grant.py`` and
   ``tests/unit/test_read_join_connected.py``.
2. **The mail pack could not load beside a connected system** (1 step,
   2026-12-09). The turn started with the Projects pack, so the email pack
   left the run. The model called ``query_inbox``. The unknown-name load
   (STL-6) asked the loader for the email pack, and the loader refused it,
   because the run held a tool of a connected system
   (``tool_packs.load_refused reason=beside_mcp``). Task 6023 lets the mail
   pack join with ``PERM_READ_GRANT_ORGS``.
3. **The residual: the tool cap.** That run held 87 tools under the cap of
   110 (``executor.pack_request_tools cap=110``): seamless tools were off for
   its organization. At that size, the email pack (31 tools) does not fit, so
   the same load now refuses with ``cap_tools`` in place of ``beside_mcp``.
   With ``SEAMLESS_TOOLS_ORGS`` on for the organization, the load fits and the
   second call runs. :func:`test_at_the_size_of_production_only_seamless_tools_fit`
   shows both. A fix of the residual changes its ``cap_tools`` half.

This file is the fence of cause 2 at the seam where it fired: the unknown-name
load of ``UnknownToolAnswer``, in a real MAF run, beside a tool of a connected
system. The 6023 fences drive the loader directly, not this path. The load and
the second call of the model are the "load the tool and retry once" of the
task: STL-6 already does it, so this adds no second retry.

Mutations, each red:

* drop ``mail_joins_connected`` from ``tool_packs._beside_mcp``
  -> test_the_unknown_name_load_brings_the_mail_pack_beside_a_system
* read the grant for any run, or for an unverified member
  -> test_without_the_grant_the_load_refuses_as_in_production
* drop mail_joins_connected, or refuse a seamless load at this size
  -> test_at_the_size_of_production_only_seamless_tools_fit

Run: ``uv run pytest tests/unit/test_unknown_tool_cause_6157.py -q``.
"""
from __future__ import annotations

from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_common import bind_run_context, clear_run_context, get_settings
from acb_skills import tool_packs as tp
from acb_skills import unknown_tool as ut
from agent_framework import Agent, FunctionTool, Message

from tests.unit.test_load_skill_tools import _dummies
from tests.unit.test_unknown_tool_answer import (
    MEMBER,
    ORG,
    RUN_KEY,
    _builder,
    _in_run,
    _own,
    _pack_tool,
    _record,
    _Scripted,
    _tool_texts,
)


@pytest.fixture(autouse=True)
def _fresh_loggers(monkeypatch: pytest.MonkeyPatch):
    """The ``info`` lines reach ``capture_logs`` whatever an earlier test set,
    as in ``test_perm_read_grant.py``."""
    import logging

    saved = structlog.get_config()
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.DEBUG))
    for module, name in ((tp, "acb_skills.tool_packs"), (ut, "acb_skills.unknown_tool")):
        monkeypatch.setattr(module, "_log", structlog.get_logger(name))
    yield
    structlog.configure(**saved)


#: The head of the answer after a load of the email pack.
LOADED = ("Not run on this call. The «email» pack is loaded now, "
          "so query_inbox is in your tools.")


def _system_tool() -> Any:
    """A tool of a connected system, as MAF makes it from an MCP server."""
    return FunctionTool(
        name="ledger-books_search_operations", func=lambda **_k: "ran",
        description="Searches the operations of a made-up system.",
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": "search_operations"},
    )


def _settings(monkeypatch: pytest.MonkeyPatch, grant: str, seamless: str = "") -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "perm_read_grant_orgs", grant, raising=False)
    monkeypatch.setattr(settings, "seamless_tools_orgs", seamless, raising=False)
    monkeypatch.setattr(settings, "held_card_writes_orgs", "", raising=False)
    # STL-6 asks the loader when CHAT_TOOL_AUTOLOAD or seamless tools are on.
    monkeypatch.setattr(ut, "autoload_enabled", lambda: True)


def _of_pack(items: list[Any], slug: str) -> list[Any]:
    """*items*, marked as tools that the pack *slug* built."""
    for item in items:
        setattr(getattr(item, "func", item), tp.PACK_SLUG_ATTR, slug)
    return items


async def _run_beside_system(ran: list[str], *, verified: bool = True,
                             full_size: bool = False) -> tuple[Any, Any]:
    """The production shape of 2026-12-09: the email pack is offered and not
    held, the run holds a tool of a connected system, and the model calls
    ``query_inbox`` twice.

    *full_size* gives the run its size of production: the Projects pack (23
    tools) is held, the request holds 92 tools, and the email pack builds 31."""
    from orchestrator._native_run_context import agent_with_providers

    email = [_pack_tool("query_inbox", ran)]
    live: list[Any] = [_own, _system_tool()]
    record = _record()
    if full_size:
        email += _of_pack(_dummies(30, "mail"), "email")
        live += [*_dummies(67, "core"), *_of_pack(_dummies(23, "proj"), "projects")]
        record = _record(held=("projects",))
    loader = tp.LoadSkillTools(offered=("email",), run_key=RUN_KEY, record=record,
                               build=_builder({"email": email}))
    client = _Scripted([("call", "query_inbox", {"title": "t"}),
                        ("call", "query_inbox", {"title": "t"}), ("text", "done")])
    agent = Agent(client=client, name="orchestrator", tools=live)
    view = agent_with_providers(
        agent, [tp.LoadSkillToolsProvider(loader), ut.UnknownToolProvider()])
    clear_run_context()
    try:
        bind_run_context(user=MEMBER, member_verified=verified)
        with _in_run(loader):
            await view.run([Message("user", ["go"])])
    finally:
        clear_run_context()
    return client, loader


async def test_the_unknown_name_load_brings_the_mail_pack_beside_a_system(monkeypatch) -> None:
    """Cause 2 with the grant on: the load joins, and the second call runs."""
    _settings(monkeypatch, ORG)
    ran: list[str] = []
    with structlog.testing.capture_logs() as logs:
        client, loader = await _run_beside_system(ran)
    assert "ledger-books_search_operations" in client.tools[0], "non-vacuity: a system is live"
    assert loader.record.holds() == ("email",)
    assert _tool_texts(client.wire[1])[0].split("\n\n", 1)[0] == LOADED
    assert "query_inbox" in client.tools[1], "the request after the load holds the tool"
    assert ran == ["query_inbox:t"], "the second call ran the tool"
    assert not [e for e in logs if e["event"] == "tool_packs.load_refused"], logs


@pytest.mark.parametrize("why", ["grant-off", "another-org", "unverified"])
async def test_without_the_grant_the_load_refuses_as_in_production(why, monkeypatch) -> None:
    """Cause 2 as production logged it on 2026-12-09: ``load_refused
    reason=beside_mcp``, and the tool never runs. The member then reads
    ``MEMBER_LINE``. A run with no verified member keeps the refusal."""
    _settings(monkeypatch, {"grant-off": "", "another-org": "org-other"}.get(why, ORG))
    ran: list[str] = []
    with structlog.testing.capture_logs() as logs:
        client, loader = await _run_beside_system(ran, verified=why != "unverified")
    assert loader.record.holds() == ()
    assert ran == []
    answer = _tool_texts(client.wire[1])[0]
    assert answer.startswith(ut.LOAD_FAILED.format(name="query_inbox", slug="email")), answer
    refused = [e for e in logs if e["event"] == "tool_packs.load_refused"]
    assert [(e["pack"], e["reason"]) for e in refused] == [("email", "beside_mcp")], refused
    answered = [e for e in logs if e["event"] == "unknown_tool.answered"]
    assert answered and answered[0]["refused"] == "email"


@pytest.mark.parametrize("seamless", [False, True], ids=["cap-110", "seamless"])
async def test_at_the_size_of_production_only_seamless_tools_fit(seamless, monkeypatch) -> None:
    """The residual cause. With the grant on and the size of the 12-09 run, the
    load fits only with seamless tools on. With them off (the cap of 110, as
    the run logged), the load refuses with ``cap_tools`` and the member still
    reads ``MEMBER_LINE``."""
    _settings(monkeypatch, ORG, seamless=ORG if seamless else "")
    ran: list[str] = []
    with structlog.testing.capture_logs() as logs:
        client, loader = await _run_beside_system(ran, full_size=True)
    assert len(client.tools[0]) == 93, "non-vacuity: the size of the 12-09 request"
    refused = [(e["pack"], e["reason"]) for e in logs if e["event"] == "tool_packs.load_refused"]
    assert ("email", "beside_mcp") not in refused, "6023: no refusal beside a system"
    if seamless:
        assert loader.record.holds() == ("projects", "email")
        assert ran == ["query_inbox:t"]
        assert refused == []
    else:
        assert loader.record.holds() == ("projects",)
        assert ran == []
        assert refused and {r for _p, r in refused} == {"cap_tools"}, refused
        assert _tool_texts(client.wire[1])[0].startswith(
            ut.LOAD_FAILED.format(name="query_inbox", slug="email"))
