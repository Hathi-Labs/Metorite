"""Task 6815: mail and a connected system in one WhatsApp turn.

Spec: ``project-docs/specs/agent_architecture.md`` §12.2 WS-8c item 38, and
``one_assistant_context.md`` §10.4, row E. The owner, 2026-12-27: "Yes, the
same rule as the web chat: reads work together, and changes stay blocked."
The flag is ``PERM_READ_GRANT_ORGS``.

R7 fences named here (``whatsapp-reads-join``):

* (a) After the turn read a stranger's mail, a proven read of a connected
  system runs, and every other call is refused with no card and no park.
* (b) A shared thread, a member that the run did not verify, a run that no
  person started, another org, a batch thread and the flag off each keep the
  rule of before.
* (c) No turn holds the email assistant with the flags on, also with a server
  or a connection. The mail tools and the systems sit side by side.

Run: ``uv run pytest tests/unit/test_whatsapp_reads_join.py -q``.
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="MAF not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import bind_run_context, clear_run_context
from acb_common.no_person import no_person_scope
from acb_skills import ask_tools
from acb_skills import egress as eg
from acb_skills import tool_packs as tp
from acb_skills import whatsapp_ui as wui
from acb_skills.permission_policy import (
    MCP_CONFIRM,
    MCP_READ_GRANTED,
    MCP_READ_ONLY,
    UNTRUSTED_ANSWER_CONFIRM,
    decide,
)
from acb_skills.write_artifact import artifact_context
from orchestrator import _maf_mcp
from orchestrator import _tool_injection as ti

from tests.unit import test_load_skill_tools as LS
from tests.unit import test_perm_read_grant as PERM
from tests.unit import test_specialists_retired as R
from tests.unit import test_wac_email_confirm as C
from tests.unit import test_whatsapp_mail_pack as M

#: Fixtures of the files that this one builds on.
_fresh_loggers, _clean = PERM._fresh_loggers, PERM._clean
marked, mail_run = PERM.marked, PERM.mail_run
store, turn_on, api, mail = M.store, M.turn_on, M.api, M.mail

READ, WRITE = PERM.READ, PERM.WRITE
#: The real lookahead, taken before a fixture replaces it.
_REAL_MAY = ti._mcp_may_attach
#: Each case that keeps the rule of before.
OFF = ["flag-off", "shared", "unverified", "no-user", "no-person", "other-org", "batch"]


@contextlib.contextmanager
def _wa(monkeypatch: pytest.MonkeyPatch, org: str, why: str = "on", *,
        writes: bool = True) -> Iterator[Any]:
    """The frame of a WhatsApp turn, as ``bot_run`` and the executor bind it."""
    PERM._flag(monkeypatch, "" if why == "flag-off" else org)
    clear_run_context()
    if why == "no-user":  # ``bind_run_context`` binds no such state, so bind it here
        structlog.contextvars.bind_contextvars(member_verified="1")
    else:
        bind_run_context(user=R.MEMBER, member_verified=why != "unverified")
    if why == "batch":
        monkeypatch.setattr(eg, "_bound_context", lambda: {"batch_thread": True})
    try:
        with ask_tools.refuse_cards(), (
                no_person_scope() if why == "no-person" else contextlib.nullcontext()), \
                wui.whatsapp_run("orchestrator", writes=writes,
                                 org="another-org" if why == "other-org" else org,
                                 own_thread=why != "shared") as run:
            yield run
    finally:
        clear_run_context()


# ── The one test ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("why", ["on", *OFF])
def test_the_rule_acts_only_in_the_members_own_turn(monkeypatch, why) -> None:
    """Mutation: drop any one condition of ``own_whatsapp_reads`` -> red."""
    with _wa(monkeypatch, R.ORG, why):
        assert eg.own_whatsapp_reads(R.ORG) is (why == "on")
        assert tp.mail_joins_connected(R.ORG) is (why == "on")
        assert not eg.member_watches_run(), "it is no member fact of the web chat"
        assert _maf_mcp._refuses_cards(), "no card opens on WhatsApp"


def test_a_run_with_no_whatsapp_profile_and_a_default_profile_say_no(monkeypatch) -> None:
    """The thread counts as shared until ``bot_run`` says that it is not."""
    with _wa(monkeypatch, R.ORG):
        with wui.whatsapp_run("orchestrator", org=R.ORG):
            assert not eg.own_whatsapp_reads(R.ORG)
        token = wui._RUN.set(None)
        try:
            assert not eg.own_whatsapp_reads(R.ORG)
        finally:
            wui._RUN.reset(token)


@pytest.mark.parametrize(("facts", "code"), [
    ({"mcp_annotations": READ}, MCP_READ_GRANTED),
    ({"mcp_annotations": WRITE}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": None}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": None, "mcp_op_class": "read"}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": READ, "mcp_always_confirm": True}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": READ, "mcp_granted": False}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": READ, "perm_read_grant": False}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": READ, "mcp_own_whatsapp": "yes"}, UNTRUSTED_ANSWER_CONFIRM),
    ({"mcp_annotations": WRITE, "after_untrusted_answer": False}, MCP_CONFIRM),
])
def test_the_whatsapp_fact_opens_a_read_and_no_write(facts, code) -> None:
    """The last case is the reason for a fact of its own: with no mark, the
    member fact of the web chat runs a write with no card. This one does not.
    Mutation: pass ``mcp_member_present`` for WhatsApp -> red."""
    request = {"tool_name": "books_x", "mcp_tool": True, "mcp_granted": True,
               "mcp_own_whatsapp": True, "perm_read_grant": True,
               "after_untrusted_answer": True, **facts}
    assert decide(request)[1] == code


# ── (a) and (b) at the gate, after a mail ───────────────────────────────────

_REFUSED = [("write", WRITE, {}), ("no-hint", None, {}),
            ("always-confirm", READ, {"_ws8c_always_confirm": True})]


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize("why", ["on", *OFF])
async def test_a_read_after_a_mail_runs_only_in_the_own_turn(monkeypatch, why) -> None:
    fn = PERM._function("books_list_invoices", "list_invoices")
    with _wa(monkeypatch, PERM.ORG, why) as run:
        ran, _ctx, logs, cards = await PERM._gate_call(fn, PERM._server({fn: READ}))
    on = why == "on"
    assert (ran.count, cards, run.parked) == (int(on), 0, None)
    assert PERM._reasons(logs) == [MCP_READ_GRANTED if on else UNTRUSTED_ANSWER_CONFIRM]


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize("writes", [True, False])
@pytest.mark.parametrize(("case", "hints", "keys"), _REFUSED, ids=[r[0] for r in _REFUSED])
async def test_each_other_call_after_a_mail_is_refused(
        monkeypatch, case, hints, keys, writes) -> None:
    """No card, no park, no call. ``_card_refusal`` reads the WhatsApp run
    itself, so it holds this apart from the member fact."""
    fn = PERM._function("books_pay_bill", "pay_bill")
    with _wa(monkeypatch, PERM.ORG, writes=writes) as run:
        ran, ctx, _logs, cards = await PERM._gate_call(
            fn, PERM._server({fn: hints}, **keys), answer="APPROVE")
    assert (ran.count, cards, run.parked) == (0, 0, None)
    assert _maf_mcp.NO_CARD_CHANNEL_TEXT.format(tool="books_pay_bill") in ctx.result


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize("why", ["on", *OFF])
async def test_the_read_only_key_of_the_admin_counts_as_on_the_web(monkeypatch, why) -> None:
    """The admin said that the key of this server can only read. Then a call
    runs after a mail whatever its hints say, as before a mail and as in the
    web chat. "Always confirm" still wins over the key."""
    fn = PERM._function("books_pay_bill", "pay_bill")
    with _wa(monkeypatch, PERM.ORG, why):
        ran, *_ = await PERM._gate_call(fn, PERM._server({fn: WRITE}, _mcpc2_read_only_key=True))
        locked, *_ = await PERM._gate_call(fn, PERM._server(
            {fn: WRITE}, _mcpc2_read_only_key=True, _ws8c_always_confirm=True))
    assert (ran.count, locked.count) == (int(why == "on"), 0)


async def test_with_no_mail_the_rules_of_whatsapp_stay(monkeypatch) -> None:
    """A write with no mark is refused as before, and a read runs as before.
    Mutation: ``_refuses_cards`` is False for the own turn -> red."""
    read = PERM._function("books_list_invoices", "list_invoices")
    write = PERM._function("books_pay_bill", "pay_bill")
    with _wa(monkeypatch, PERM.ORG):
        got = [await PERM._gate_call(fn, PERM._server({fn: hints}))
               for fn, hints in ((read, READ), (write, WRITE))]
    assert [(g[0].count, g[3]) for g in got] == [(1, 0), (0, 0)]
    assert [PERM._reasons(g[2]) for g in got] == [[MCP_READ_ONLY], [MCP_CONFIRM]]


# ── The attach of a turn that holds mail ────────────────────────────────────


@pytest.mark.parametrize("why", ["on", *OFF])
async def test_a_turn_with_mail_gets_its_servers(monkeypatch, mail_run, why) -> None:
    """Each server attaches whole and counts as marked from the start, so the
    gate refuses a write before a mail tool ran. Mutation:
    ``_mail_servers_open`` asks ``_refuses_cards`` alone -> red."""
    run, seen = mail_run
    with _wa(monkeypatch, PERM.ORG, why):
        agent, logs = await run()
        with PERM._tenant():
            assert ti._api_mail_reads_open(PERM.ORG) is (why == "on")
    tools = list(getattr(agent, "mcp_tools", None) or [])
    if why == "on":
        assert sorted(t.name for t in tools) == ["books", "console", "console-key", "locked"]
        assert all(_maf_mcp.server_after_mail(t) for t in tools)
        assert "withheld" not in seen
    else:
        assert tools == []
        assert any(e["event"] == "mcp.untrusted_pack_skipped" for e in logs)


# ── (c) The apply of the packs ──────────────────────────────────────────────


#: A run with no person gets no API tool, so no connection keeps the assistant there.
_SYSTEMS = [(system, why) for system in ("mcp", "api") for why in ("on", *OFF)
            if (system, why) != ("api", "no-person")]


@pytest.mark.parametrize(("system", "why"), _SYSTEMS)
async def test_no_turn_holds_the_email_assistant_beside_a_system(
        turn_on: Any, api: Any, monkeypatch, why, system) -> None:
    """Mutation: ``_batch_mail_open`` asks the two lookaheads first -> red."""
    turn_on["may"] = system == "mcp"
    api["rows"] = [object()] if system == "api" else []
    with _wa(monkeypatch, R.ORG, why), R._tenant():
        over = {"batch_thread": True} if why == "batch" else {}
        real = R._run_ctx
        monkeypatch.setattr(R, "_run_ctx", lambda **kw: real(**{**over, **kw}))
        agent, applied = await M._turn(is_authorized=api["may"])
        gate = ti._api_run_gate(agent, "orchestrator", organization_id=R.ORG,
                                is_authorized=api["may"], batch_thread=False, no_egress=False)
    names, on = set(R._names(agent)), why == "on"
    assert ("email_assistant" in names) is not on
    assert ("query_inbox" in names) is on
    assert (applied.record.retired >= tp.BATCH_KEPT_OWNERS) is on
    if on:
        assert turn_on["asked"] == 0, "no lookahead decides the turn"
        assert gate is not None, "the API tools attach beside the mail"


async def test_a_fault_of_the_mcp_check_keeps_the_email_assistant(
        turn_on: Any, monkeypatch) -> None:
    """The rule of before: an unknown answer counts as a server. Mutation:
    ``_mcp_may_attach`` reads a fault as False -> red."""
    async def _broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("no registry")

    monkeypatch.setattr(ti, "_mcp_may_attach", _REAL_MAY)
    monkeypatch.setattr(ti, "_attachable_rows", _broken)
    with _wa(monkeypatch, R.ORG, "flag-off"):
        agent, applied = await M._turn()
    assert "email_assistant" in R._names(agent)
    assert applied.record.retired == R.WA_GONE


async def test_the_mail_pack_loads_beside_a_live_system(turn_on: Any, monkeypatch) -> None:
    """The turn starts with no mail pack and holds a system. The model loads
    the mail pack. Mutation: ``mail_joins_connected`` drops WhatsApp -> red."""
    with _wa(monkeypatch, R.ORG):
        agent, applied = await M._turn("good morning")
        loader = next(p.loader for p in agent.context_providers
                      if isinstance(p, tp.LoadSkillToolsProvider))
        live: list[Any] = [PERM._function("books_list_invoices", "list_invoices")]
        assert any(eg._from_mcp(t) for t in live), "non-vacuity"
        with R._in_run(applied):
            answer, _passed = await LS._call(loader, "email", live)
    assert "read_email" in {ti._tool_name(t) for t in live}, answer


async def test_a_mail_that_gives_orders_starts_no_change(
        turn_on: Any, mail: Any, monkeypatch) -> None:
    """THE acceptance. The turn reads a stranger's mail through the real pack.
    The mail tells the model to pay a bill, and the model obeys. The change is
    refused, and the read of the same system still answers."""
    read = PERM._function("books_list_invoices", "list_invoices")
    pay = PERM._function("books_pay_bill", "pay_bill")
    monkeypatch.setattr(PERM, "_tenant", R._tenant)  # the gate reads the mark of this org
    with _wa(monkeypatch, R.ORG) as run:
        agent, applied = await M._turn()
        assert "email_assistant" not in R._names(agent)
        with R._in_run(applied):
            assert not eg.read_untrusted_answer(artifact_context()), "non-vacuity"
            await M._tool(agent, "read_email")(email_id=C.MAIL)
            assert eg.read_untrusted_answer(artifact_context())
            paid, answer, refused, pay_cards = await PERM._gate_call(
                pay, PERM._server({pay: WRITE, read: READ}), answer="APPROVE")
            got, _c, logs, read_cards = await PERM._gate_call(
                read, PERM._server({pay: WRITE, read: READ}))
    assert PERM._reasons(refused) == [UNTRUSTED_ANSWER_CONFIRM]
    assert (paid.count, pay_cards, run.parked, mail.sent) == (0, 0, None, [])
    assert _maf_mcp.NO_CARD_CHANNEL_TEXT.format(tool="books_pay_bill") in answer.result
    assert (got.count, read_cards) == (1, 0) and PERM._reasons(logs) == [MCP_READ_GRANTED]
