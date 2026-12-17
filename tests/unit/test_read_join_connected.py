"""Task 6023: the mail pack joins a run that holds a connected system.

Spec: ``project-docs/specs/agent_architecture.md`` §12.2 WS-8c item 36. The
owner, 2026-12-07 (task 5527) and 2026-12-10: no READ is held because the chat
reads outside content, across the app. A WRITE or a SEND still shows its
approval card. PERM-1 let a connected system join after mail. This is the
other direction: the mail pack loads while the run holds tools of an MCP
server or of an API connection. The flag is ``PERM_READ_GRANT_ORGS``.

R7 fences named here (``read-join-connected``):

* (a) In a real run of the orchestrator beside a real MCP server, the model
  loads the mail pack. Mutation: drop ``mail_joins_connected`` from
  ``tool_packs._beside_mcp`` -> red.
* (b) THE WRITE GUARD. In that run, after a mail tool ran, a write of the
  connected system asks one card, a mail send does not send, a platform tool
  that reaches outside asks one card, and a store write is refused. The codes
  equal those of a chat that read mail before the run. Mutation: drop the mark
  of ``_tool_injection._pack_call`` -> the write runs with no card -> red.
* (c) With the flag off, or with no member who watches, the load refuses as
  before, and the catalog line keeps its note.
* (d) A run that holds the mail pack at its start gets the mirror tools and
  ``data_query`` too. ``data_fetch`` stays out, because it keeps a copy.
* (e) TURN 2. The pack that turn 1 loaded is sticky, so turn 2 starts with
  it. The connected system stays whole: a proven read shows no card, each
  other tool shows one, and an "always confirm" system asks for each call.
  Mutation: drop ``server_after_mail`` AND the mark from the gate -> red.

Run: ``uv run pytest tests/unit/test_read_join_connected.py -q``.
"""
from __future__ import annotations

import contextlib
import json
import types
from collections.abc import Iterator
from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import bind_run_context, clear_run_context, get_settings
from acb_skills import egress as eg
from acb_skills import tool_packs as tp
from acb_skills.permission_policy import (
    MCP_MEMBER_RUN,
    MCP_READ_GRANTED,
    UNTRUSTED_ANSWER_CONFIRM,
)
from orchestrator import _maf_mcp
from orchestrator import _tool_injection as ti
from orchestrator import executor as ex

from tests.unit import test_load_skill_tools as LS
from tests.unit import test_perm_read_grant as PERM
from tests.unit._maf_mcp_fakes import RegistrySpy, local_mcp_server, row, set_flag
from tests.unit._native_maf_harness import ScriptedModel, parse_frames, text_turn, tool_turn

#: The autouse fixtures of the two files that this one builds on.
store, _fresh_pack_costs = LS.store, LS._fresh_pack_costs
_fresh_loggers, _clean = PERM._fresh_loggers, PERM._clean

ORG, MEMBER, EA = LS.ORG, LS.MEMBER, LS.EA
SERVER = "probe-srv"
ECHO, WRITE = f"{SERVER}_echo", f"{SERVER}_delete_record"
#: A tool with no hint at all, as the one call tool of some systems.
NOTE = f"{SERVER}_plain_note"


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "perm_read_grant_orgs", value, raising=False)


# ── The real run ────────────────────────────────────────────────────────────


class _Turn:
    """What one scripted turn did: the cards that it showed, the calls that
    reached the server, the answer of each tool call and the gate codes."""

    def __init__(self) -> None:
        self.cards: list[dict[str, Any]] = []
        self.server: list[str] = []
        self.sent: list[Any] = []
        self.results: dict[str, str] = {}
        self.codes: dict[str, list[str]] = {}
        self.first: dict[str, Any] = {}
        self.events: list[dict[str, Any]] = []

    def cards_of(self, name: str) -> list[dict[str, Any]]:
        return [c for c in self.cards if name in json.dumps(c)]


def _real_mail(monkeypatch: pytest.MonkeyPatch, turn: _Turn) -> Any:
    """The REAL email assistant, with no network. Each POST lands in
    ``turn.sent``, so a test sees a send."""
    module = ti._pack_owner_module(EA)
    assert module is not None

    async def _get(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {}

    async def _post(path: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        turn.sent.append(path)
        return {}

    async def _name(_account: str) -> str:
        return "Work · jane@acme.test"

    async def _no_note(*_a: Any, **_k: Any) -> str:
        return ""

    async def _same_cc(_account: str, _to: Any, cc: list[str], _bcc: Any) -> Any:
        return cc, []

    for attr, fake in (("_get", _get), ("_post", _post), ("_mailbox_name", _name),
                       ("_usual_mailbox_note", _no_note), ("_always_copy_cc", _same_cc),
                       ("_edit_card_open", lambda: False)):
        assert hasattr(module, attr), attr
        monkeypatch.setattr(module, attr, fake)
    return module


def _run(monkeypatch: pytest.MonkeyPatch, steps: list[tuple[str, dict[str, Any]]], *,
         run_id: str, answer: str = "REJECT", words: str = LS.WORDS,
         **server_keys: Any) -> _Turn:
    """One turn of the member's own web chat: the REAL orchestrator, the REAL
    ``run_agent_stream``, the REAL email assistant and a REAL MCP server on
    127.0.0.1. The model calls each of *steps*, one a request. Each card gets
    *answer*. The server holds ``echo`` (a read) and ``delete_record`` (a
    write)."""
    turn = _Turn()
    LS._flag(monkeypatch, True)
    LS._held_card_off(monkeypatch)
    _real_mail(monkeypatch, turn)

    async def _authorizer(*_a: Any, **_k: Any) -> Any:
        return lambda _service: True

    monkeypatch.setattr(ex, "_integration_authorizer", _authorizer)
    real = ex.run_agent_stream

    async def watched(*a: Any, **k: Any) -> Any:
        async for line in real(*a, **k):
            for event in parse_frames([line]):
                if event.get("name") == "confirmation_requested":
                    turn.cards.append(event["value"])
                    ex._pending_user_input[event["value"]["request_id"]].set_result(
                        {"answer": answer})
            yield line

    with monkeypatch.context() as mp, local_mcp_server() as srv:
        mp.setattr(ex, "run_agent_stream", watched)
        set_flag(mp, ORG)
        spy = RegistrySpy([row(SERVER, org=ORG, url=srv.url, **server_keys)]).install(mp)
        # The lookahead of the plan reads the same row, as the real registry does.
        from gateway.connections import mcp as registry

        async def _meta(org: str, **_k: Any) -> list[Any]:
            return await spy._servers_for_org(org)

        mp.setattr(registry, "enabled_meta", _meta)
        PERM._stub_pin(mp, srv.url)
        model = ScriptedModel([
            *(tool_turn(name, json.dumps(args), call_id=f"c{i}")
              for i, (name, args) in enumerate(steps)),
            text_turn("Done."),
        ])
        with structlog.testing.capture_logs() as logs:
            turn.events = LS._drive(mp, model, run_id, words=words)
        turn.server = list(srv.calls)
    kinds = [e.get("type") for e in turn.events]
    assert kinds[-1] == "RUN_FINISHED" and "RUN_ERROR" not in kinds, turn.events
    turn.first = model.bodies[0]
    for i, (name, _args) in enumerate(steps):
        turn.results[name] = LS._tool_result(model.bodies[-1], f"c{i}")
    for line in logs:
        if line.get("event") == "permission.decision":
            turn.codes.setdefault(str(line.get("tool")), []).append(str(line.get("reason")))
    return turn


LOAD = (tp.LOAD_TOOL, {"pack": "email"})
READ_MAIL = ("query_inbox", {})
SEND = ("send_email", {"account_id": "acc-1", "to": ["kim@else.test"], "subject": "Hi",
                       "body": "The total is 4"})
#: A platform tool of the base that reaches outside: it has no annotation.
OUTSIDE = ("run_workflow", {"workflow": "month end"})
STORE = ("save_memory", {"fact": "The total is 4"})
SYSTEM_READ, SYSTEM_WRITE = (ECHO, {"text": "total"}), (WRITE, {"record_id": "r-9"})
SYSTEM_NOTE = (NOTE, {"text": "paid"})


def _description(turn: _Turn) -> str:
    (found,) = [t["function"]["description"] for t in turn.first["tools"]
                if t["function"]["name"] == tp.LOAD_TOOL]
    return str(found)


def test_the_mail_pack_loads_beside_a_connected_system(store, monkeypatch) -> None:
    """(a) The production case of 2026-12-10, in the order of that run: the
    chat reads a connected system, then loads the mail pack and reads mail,
    then reads the system again. No step is refused, and no read shows a
    card."""
    _flag(monkeypatch, ORG)
    turn = _run(monkeypatch, [SYSTEM_READ, LOAD, READ_MAIL], run_id="run-6023-a")
    assert turn.results[tp.LOAD_TOOL].startswith("Loaded the Email tools"), turn.results
    assert "Not run" not in turn.results["query_inbox"]
    assert turn.server == ["total"] and turn.cards == []
    # The catalog does not tell the model that the load fails, and the weaker
    # helper of mail leaves the run, as in a run with no connected system.
    assert tp.LOAD_MCP_NOTE not in _description(turn)
    assert "email_assistant" not in LS._tool_names(turn.first)


def test_the_connected_system_still_reads_after_the_mail_pack_joined(
        store, monkeypatch) -> None:
    """(a) The read of the system after a mail tool ran: a granted read, with
    no card (PERM-1)."""
    _flag(monkeypatch, ORG)
    turn = _run(monkeypatch, [LOAD, READ_MAIL, SYSTEM_READ], run_id="run-6023-a2")
    assert turn.codes[ECHO] == [MCP_READ_GRANTED]
    assert turn.server == ["total"] and turn.cards == []


# ── (b) The write guard ─────────────────────────────────────────────────────

_WRITES = [SYSTEM_WRITE, SEND, OUTSIDE, STORE]


def _no_write_ran(turn: _Turn) -> None:
    """One card for the write of the system, one for the tool that reaches
    outside, and nothing written or sent: the member said no to each card."""
    assert turn.codes[WRITE] == [UNTRUSTED_ANSWER_CONFIRM]
    assert turn.codes[OUTSIDE[0]] == [UNTRUSTED_ANSWER_CONFIRM]
    assert len(turn.cards) == 2, turn.cards
    assert len(turn.cards_of("delete_record")) == 1
    assert len(turn.cards_of("run_workflow")) == 1
    assert turn.server == [], "the write never reached the server"
    assert turn.results[WRITE].startswith(_maf_mcp.DENIED_TEXT.format(tool=WRITE))
    assert turn.results[OUTSIDE[0]].startswith("run_workflow did not run.")
    assert turn.results[STORE[0]].startswith("save_memory did not run.")
    assert turn.sent == [], "no mail left"


@pytest.mark.parametrize("seamless", ["", "*"], ids=["packs", "seamless"])
def test_after_a_late_join_each_write_still_asks(seamless, store, monkeypatch) -> None:
    """(b) THE fence that blocks a merge. The run holds a connected system,
    the mail pack joins in the middle, and a mail tool runs. Then a write of
    the system, a mail send, a platform tool that reaches outside and a store
    write each meet their guard, with ``SEAMLESS_TOOLS_ORGS`` off and on."""
    _flag(monkeypatch, ORG)
    monkeypatch.setattr(get_settings(), "seamless_tools_orgs", seamless, raising=False)
    turn = _run(monkeypatch, [LOAD, READ_MAIL, *_WRITES], run_id="run-6023-b")
    assert turn.results[tp.LOAD_TOOL].startswith("Loaded the Email tools"), "non-vacuity"
    assert ECHO in LS._tool_names(turn.first), "non-vacuity: the system came first"
    assert turn.codes.get("query_inbox"), "non-vacuity: the mail tool ran"
    _no_write_ran(turn)
    # The send tool is in the run, and its call is held: the chat read mail.
    assert turn.results["send_email"] == eg.EGRESS_HELD_PACK_ANSWER.format(name="send_email")


def test_the_guard_is_the_guard_of_a_chat_that_read_mail_first(store, monkeypatch) -> None:
    """(b) The same four writes in a chat that read mail BEFORE the run, which
    is the rule of PERM-1. Each write meets the same code and the same card."""
    _flag(monkeypatch, ORG)
    LS._mark_chat()
    turn = _run(monkeypatch, [LOAD, READ_MAIL, *_WRITES], run_id="run-6023-c")
    _no_write_ran(turn)


def test_an_approved_write_after_a_late_join_runs_once(store, monkeypatch) -> None:
    """(b) The card is the guard, and not a refusal: a write that the member
    approves runs, one time."""
    _flag(monkeypatch, ORG)
    turn = _run(monkeypatch, [LOAD, READ_MAIL, SYSTEM_WRITE], run_id="run-6023-d",
                answer="APPROVE")
    assert turn.codes[WRITE] == [UNTRUSTED_ANSWER_CONFIRM] and len(turn.cards) == 1
    assert turn.server == ["delete:r-9"]


def test_a_system_set_to_always_confirm_asks_for_each_call(store, monkeypatch) -> None:
    """(b) A run that holds mail at its start leaves such a server out. After a
    late join the server is in the run, so each call of it asks the card, a
    read too: "always confirm" takes the grant back."""
    _flag(monkeypatch, ORG)
    turn = _run(monkeypatch, [LOAD, READ_MAIL, SYSTEM_READ, SYSTEM_WRITE],
                run_id="run-6023-e", always_confirm=True)
    assert turn.codes[ECHO] == [UNTRUSTED_ANSWER_CONFIRM]
    assert turn.codes[WRITE] == [UNTRUSTED_ANSWER_CONFIRM]
    assert len(turn.cards) == 2 and turn.server == []


def test_a_send_before_any_mail_read_shows_its_own_card(store, monkeypatch) -> None:
    """(b) The pack joined late and no mail was read, so the chat has no mark.
    The send still shows the card of the send itself. The write of the system
    has no outside text behind it, so it follows the rule of a member's run
    (MCP-NC1), as in a chat with no mail pack."""
    _flag(monkeypatch, ORG)
    turn = _run(monkeypatch, [LOAD, SEND, SYSTEM_WRITE], run_id="run-6023-f")
    assert len(turn.cards) == 1 and "kim@else.test" in json.dumps(turn.cards[0])
    assert turn.sent == [], "the member said no"
    assert turn.codes[WRITE] == [MCP_MEMBER_RUN]


async def test_a_pack_that_joined_before_mail_asks_the_card_after_it(
        store, monkeypatch) -> None:
    """(b) A platform tool of another pack that reaches outside. That pack
    joined first and its tool ran. Then the mail pack joined late beside a
    connected system, and a mail tool ran. The next call of the same tool asks
    the member's card, and a no means that it does not run."""
    from acb_skills import ask_tools

    _flag(monkeypatch, ORG)
    seen: list[dict[str, Any]] = []
    cards: list[str] = []

    async def _no(title: str, *_a: Any, **_k: Any) -> bool:
        cards.append(title)
        return False

    monkeypatch.setattr(ask_tools, "request_confirmation", _no)
    LS._stub_email(monkeypatch, seen)
    LS._x_packs(monkeypatch, {"px": 1})
    monkeypatch.setitem(ti._PACK_OWNER_MODULES, LS.X_OWNER, LS._stub_owner(("px_t0",), seen))
    loader = LS._loader(LS._record(), offered=("px", "email"))
    live = [*LS._dummies(20), _mcp_tool()]

    async def call(name: str) -> str:
        return str(await {eg.tool_name(t): t for t in live}[name].func())

    with _member_run(loader):
        first, _ = await LS._call(loader, "px", live)
        await call("px_t0")
        assert cards == [], "non-vacuity: a clear chat asks nothing"
        second, _ = await LS._call(loader, "email", live)
        await call("query_inbox")
        refused = await call("px_t0")
    assert first.startswith("Loaded") and second.startswith("Loaded the Email tools"), second
    assert [s["tool"] for s in seen] == ["px_t0", "query_inbox"]
    assert len(cards) == 1 and "px_t0" in cards[0]
    assert refused == ti.UNTRUSTED_ANSWER_REFUSED.format(tool="px_t0")


# ── (e) Turn 2: the run starts with the mail pack ───────────────────────────


def _turn_one(monkeypatch: pytest.MonkeyPatch, **server_keys: Any) -> None:
    """Turn 1 of the chat: the mail pack joins late, and a mail tool runs."""
    turn = _run(monkeypatch, [LOAD, READ_MAIL], run_id="run-6023-one", **server_keys)
    assert turn.results[tp.LOAD_TOOL].startswith("Loaded the Email tools"), turn.results


def _starts_with_mail(turn: _Turn) -> None:
    names = LS._tool_names(turn.first)
    assert "query_inbox" in names, "non-vacuity: the run starts with the mail pack"
    assert {ECHO, WRITE, NOTE} <= set(names), "each tool of the system is in the run"


def test_turn_two_reads_the_system_with_no_card(store, monkeypatch) -> None:
    """(e) a. The tool that says it only reads."""
    _flag(monkeypatch, ORG)
    _turn_one(monkeypatch)
    turn = _run(monkeypatch, [SYSTEM_READ], run_id="run-6023-two")
    _starts_with_mail(turn)
    assert turn.codes[ECHO] == [MCP_READ_GRANTED]
    assert turn.cards == [] and turn.server == ["total"]


@pytest.mark.parametrize("answer", ["REJECT", "APPROVE"])
@pytest.mark.parametrize(("step", "ran"), [
    (SYSTEM_NOTE, "note:paid"), (SYSTEM_WRITE, "delete:r-9")], ids=["no-hint", "write"])
def test_turn_two_asks_one_card_for_each_other_tool(
        step, ran, answer, store, monkeypatch) -> None:
    """(e) b. THE case of a customer whose system is one tool with no read
    hint. A no never reaches the server. A yes runs the call one time."""
    _flag(monkeypatch, ORG)
    _turn_one(monkeypatch)
    turn = _run(monkeypatch, [step], run_id="run-6023-two", answer=answer)
    _starts_with_mail(turn)
    assert turn.codes[step[0]] == [UNTRUSTED_ANSWER_CONFIRM] and len(turn.cards) == 1
    assert turn.server == ([ran] if answer == "APPROVE" else [])


def test_turn_two_asks_for_each_call_of_an_always_confirm_system(store, monkeypatch) -> None:
    """(e) c. The system is in the run, and a read of it asks the card too."""
    _flag(monkeypatch, ORG)
    _turn_one(monkeypatch, always_confirm=True)
    turn = _run(monkeypatch, [SYSTEM_READ, SYSTEM_NOTE], run_id="run-6023-two",
                always_confirm=True)
    _starts_with_mail(turn)
    assert turn.codes[ECHO] == turn.codes[NOTE] == [UNTRUSTED_ANSWER_CONFIRM]
    assert len(turn.cards) == 2 and turn.server == []


def test_turn_two_keeps_the_whole_write_guard(store, monkeypatch) -> None:
    """(e) The four writes of (b), in the run that starts with the pack."""
    _flag(monkeypatch, ORG)
    _turn_one(monkeypatch)
    turn = _run(monkeypatch, _WRITES, run_id="run-6023-two")
    _starts_with_mail(turn)
    _no_write_ran(turn)


def test_a_mail_run_in_a_clear_chat_asks_the_card_too(store, monkeypatch) -> None:
    """(e) The words of the member choose the pack, and no mail tool ran, so
    the chat has no mark. The page facts of the mail app can name the subject
    of a mail in such a run, so the gate counts it as marked from its start."""
    _flag(monkeypatch, ORG)
    turn = _run(monkeypatch, [SYSTEM_NOTE], run_id="run-6023-two", words="check my inbox")
    _starts_with_mail(turn)
    assert turn.codes[NOTE] == [UNTRUSTED_ANSWER_CONFIRM] and len(turn.cards) == 1
    assert turn.server == []


def test_with_the_flag_off_a_mail_run_gets_no_system(store, monkeypatch) -> None:
    """(e) The flag off: the run that starts with the pack gets no server, as
    before (OA-7b)."""
    _flag(monkeypatch, "")
    turn = _run(monkeypatch, [READ_MAIL], run_id="run-6023-off2", words="check my inbox")
    names = LS._tool_names(turn.first)
    assert "query_inbox" in names, "non-vacuity: the run starts with the mail pack"
    assert not [n for n in names if n.startswith(SERVER)]


# ── (c) The flag, the member and the texts ──────────────────────────────────


def _mcp_tool() -> Any:
    item = LS._dummies(1, "books")[0]
    item.additional_properties["_mcp_is_tool"] = True
    assert eg._from_mcp(item), "non-vacuity: the egress rule reads it as a connected system"
    return item


@contextlib.contextmanager
def _member_run(loader: Any, *, verified: bool = True, **over: Any) -> Iterator[None]:
    """The frame of a run that a verified member started and watches."""
    clear_run_context()
    try:
        bind_run_context(user=MEMBER, member_verified=verified)
        with LS._in_run(loader, **over):
            yield
    finally:
        clear_run_context()


@pytest.mark.parametrize("seamless", ["", "*"], ids=["packs", "seamless"])
@pytest.mark.parametrize("flag", [ORG, "*"])
async def test_the_load_joins_with_the_flag_on(flag, seamless, store, monkeypatch) -> None:
    """The load joins, with ``SEAMLESS_TOOLS_ORGS`` off and on."""
    _flag(monkeypatch, flag)
    monkeypatch.setattr(get_settings(), "seamless_tools_orgs", seamless, raising=False)
    LS._stub_email(monkeypatch)
    loader = LS._loader(LS._record())
    with _member_run(loader):
        answer, _ = await LS._call(loader, "email", [*LS._dummies(20), _mcp_tool()])
    assert answer.startswith("Loaded the Email tools"), answer


@pytest.mark.parametrize("why", ["flag-off", "another-org", "unverified", "batch", "no-member"])
async def test_each_other_run_refuses_as_before(why, store, monkeypatch) -> None:
    """(c) The flag off, another organization, and a run with no verified
    member who watches it keep the refusal of before, byte for byte."""
    _flag(monkeypatch, {"flag-off": "", "another-org": "org-other"}.get(why, ORG))
    LS._stub_email(monkeypatch)
    loader = LS._loader(LS._record())
    over: dict[str, Any] = {"batch": {"batch_thread": True}, "no-member": {"member": ""}}.get(
        why, {})
    with _member_run(loader, verified=why != "unverified", **over):
        answer, _ = await LS._call(loader, "email", [*LS._dummies(20), _mcp_tool()])
    assert answer == tp.LOAD_BESIDE_MCP.format(label="Email", owner=EA)
    assert loader.record.holds() == ()


@pytest.mark.parametrize("flag", [ORG, ""])
async def test_a_load_before_the_first_request_follows_the_same_rule(
        flag, store, monkeypatch) -> None:
    """Layer (c): the pack that the turn kind asks for joins before the first
    request. MAF keeps the server apart from the tool list there."""
    _flag(monkeypatch, flag)
    LS._stub_email(monkeypatch)
    loader = LS._loader(LS._record())
    loader.set_early(("email",))
    agent = types.SimpleNamespace(
        default_options={"tools": LS._dummies(20)}, mcp_tools=[_mcp_tool()])
    with _member_run(loader):
        out = await loader._build_early(agent, types.SimpleNamespace(tools=[]))
    assert loader.record.holds() == (("email",) if flag else ())
    assert len(out) == (1 if flag else 0)


@pytest.mark.parametrize("flag", [ORG, ""])
async def test_a_found_mail_tool_follows_the_same_rule(flag, monkeypatch) -> None:
    """``find_tools`` asks the one rule (``_admit_found``). A fault of the flag
    read refuses."""
    _flag(monkeypatch, flag)
    run = LS._record()
    with _member_run(LS._loader(run)):
        got = tp._admit_found(tp.pack("email"), [_mcp_tool()], run.org)
        assert got == (None if flag else tp.FIND_BESIDE_MCP.format(label="Email", owner=EA))
        monkeypatch.setattr("acb_skills.permission_policy.read_grant_on",
                            lambda *_a: 1 / 0)
        assert tp._admit_found(tp.pack("email"), [_mcp_tool()], run.org), "a fault refuses"


def test_with_the_flag_off_the_run_is_as_before(store, monkeypatch) -> None:
    """(c) The flag off, in the real run: the load refuses, the catalog keeps
    its note, and the helper of mail stays, because the registry holds a
    server."""
    _flag(monkeypatch, "")
    turn = _run(monkeypatch, [LOAD], run_id="run-6023-off")
    assert turn.results[tp.LOAD_TOOL] == tp.LOAD_BESIDE_MCP.format(label="Email", owner=EA)
    assert tp.LOAD_MCP_NOTE in _description(turn)
    assert "email_assistant" in LS._tool_names(turn.first)


def test_the_catalog_note_is_the_only_change_of_the_description() -> None:
    plain = tp.load_tool(("email", "crm-records")).description
    joins = tp.load_tool(("email", "crm-records"), mail_joins=True).description
    assert tp.LOAD_MCP_NOTE in plain and plain.replace(tp.LOAD_MCP_NOTE, "") == joins


# ── (d) The reads of a run that holds mail at its start ─────────────────────


@pytest.mark.parametrize("mail", [True, False])
async def test_a_mail_run_gets_each_read_tool_of_the_api_step(mail, monkeypatch) -> None:
    """(d) The mirror tools and ``data_query`` only read, so a run that holds
    the mail pack gets them. ``data_fetch`` keeps a copy of the rows
    (``datasets.md`` §4.4), so it stays out. The gate of the step
    (``_api_run_gate``) lets such a run through only with the flag on
    (``test_perm_read_grant.py``, ``test_api_chat_tools.py``)."""
    from orchestrator import api_tools, data_tools, mirror_tools

    seen: dict[str, Any] = {}

    async def _api(_agent: Any, **_k: Any) -> list[str]:
        return list(api_tools.TOOL_NAMES)

    async def _mirror(_agent: Any, **_k: Any) -> list[str]:
        seen["mirror"] = True
        return list(mirror_tools.TOOL_NAMES)

    async def _data(_agent: Any, *, fetch: bool, **_k: Any) -> list[str]:
        seen["fetch"] = fetch
        return [data_tools.QUERY_TOOL]

    monkeypatch.setattr(ti, "_api_run_gate", lambda *_a, **_k: (ORG, MEMBER, lambda _p: True))
    monkeypatch.setattr(api_tools, "attach", _api)
    monkeypatch.setattr(mirror_tools, "attach", _mirror)
    monkeypatch.setattr(data_tools, "attach", _data)
    agent = PERM._mail_agent() if mail else PERM.native_agent()
    names = await ti._inject_api_connections(agent, "orchestrator", organization_id=ORG)
    assert seen == {"mirror": True, "fetch": not mail}
    assert set(api_tools.TOOL_NAMES) <= set(names)


def test_no_tool_of_the_api_step_writes() -> None:
    """(b) The API half of the write guard. No tool of an API connection writes
    today, so a late mail pack meets no API write. A new API tool fails here
    until its author states that its write asks the card."""
    from orchestrator import api_tools, data_tools, mirror_tools

    assert set(api_tools.TOOL_NAMES) == {
        "api_find_operations", "api_describe_operation", "api_read"}
    assert set(mirror_tools.TOOL_NAMES) == {
        "mirror_find_objects", "mirror_read_records", "mirror_count_records"}
    assert set(data_tools.TOOL_NAMES) == {"data_query", "data_fetch"}


def test_the_hold_note_is_true_beside_a_write_tool(monkeypatch) -> None:
    """After a late join, a connected system keeps its write tools in the run,
    each behind the card. So the note of the held pack may not say that the
    chat holds none. It says that such a tool asks the member first."""
    note = eg.EGRESS_HOLD_READS_NOTE
    assert "is not in this chat" not in note
    assert "approval" in note and "read tools of a connected system" in note


