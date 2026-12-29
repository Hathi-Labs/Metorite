"""Tests for the copilot's meeting context pack.

Context is what separates a copilot that says "someone raised a concern" from
one that says "Acme churned over pricing last year — ask about their renewal
date". Three independent layers feed it, and the load-bearing property is that
**each one degrades on its own**: no brief, no history, an agent that times out,
Zoho not connected — every combination must still yield a usable copilot.
"""
from __future__ import annotations

import asyncio

from gateway.routes.notes import copilot_context as cc

# ── rendering ────────────────────────────────────────────────────────────────

def test_prompt_leads_with_what_the_human_said() -> None:
    """The user's briefing is the most trustworthy context — usually the only
    source that knows what the meeting is FOR — so it goes first."""
    pack = cc.ContextPack(
        brief="Pricing negotiation with Acme. They churned in 2024.",
        attendees=["Priya", "Alex"],
        past=["Q3 review (12 Mar): agreed to revisit pricing"],
        open_actions=["Send the revised quote"],
        systems={"crm": "Acme — Enterprise, renewal due in 6 weeks."},
    )
    out = pack.as_prompt()
    assert out.index("WHY THIS MEETING") < out.index("PREVIOUSLY")
    assert out.index("PREVIOUSLY") < out.index("CRM")
    assert "Priya, Alex" in out


def test_missing_layers_are_simply_absent() -> None:
    """No brief and no connectors must not produce empty headings or noise."""
    pack = cc.ContextPack(past=["Kickoff (01 Jan): scope agreed"])
    out = pack.as_prompt()
    assert "PREVIOUSLY" in out
    assert "WHY THIS MEETING" not in out
    assert "CRM" not in out


def test_empty_pack_is_detectable_and_renders_to_nothing() -> None:
    """The console tells the user their copilot is flying blind — that needs a
    truthful signal, not an empty string that looks like context."""
    assert cc.ContextPack().is_empty is True
    assert cc.ContextPack().as_prompt() == ""
    assert cc.ContextPack(brief="x").is_empty is False


def test_attendees_alone_do_not_count_as_context() -> None:
    """Knowing who is in the room says nothing about the meeting."""
    assert cc.ContextPack(attendees=["Priya"]).is_empty is True


# ── attendee parsing ─────────────────────────────────────────────────────────

def test_attendee_names_prefer_names_and_fall_back_to_email() -> None:
    raw = [{"name": "Priya", "email": "p@acme.com"}, {"email": "alex@acme.com"}]
    assert cc.attendee_names(raw) == ["Priya", "alex@acme.com"]


def test_attendee_emails_are_lowercased_and_deduped() -> None:
    raw = [{"email": "P@Acme.com"}, {"email": "p@acme.com"}, {"name": "no email"}]
    assert cc.attendee_emails(raw) == ["p@acme.com"]


def test_malformed_attendees_are_survivable() -> None:
    for bad in (None, "not a list", [None, 42, {}]):
        assert cc.attendee_names(bad) == []
        assert cc.attendee_emails(bad) == []


# ── past-meeting summarisation ───────────────────────────────────────────────

def test_past_meeting_renders_as_one_jogging_line() -> None:
    import datetime as dt

    line = cc.summarise_past(
        "Q3 review", dt.datetime(2026, 3, 12), "# Notes\nAgreed to revisit pricing"
    )
    assert "Q3 review" in line and "12 Mar" in line
    assert "#" not in line          # markdown stripped
    assert "\n" not in line         # stays one line


def test_past_meeting_survives_missing_pieces() -> None:
    assert "Untitled meeting" in cc.summarise_past(None, None, None)


def test_long_summary_is_clipped_so_history_cant_bloat_the_prompt() -> None:
    line = cc.summarise_past("T", None, "word " * 500)
    assert len(line) < 250


# ── caps ─────────────────────────────────────────────────────────────────────

def test_the_pack_is_capped_on_every_axis() -> None:
    """It rides in EVERY copilot prompt, so it's recurring cost — an
    uncapped history would quietly raise the price of every suggestion."""
    assert cc._MAX_PAST_MEETINGS <= 5
    assert cc._MAX_OPEN_ACTIONS <= 10
    assert cc._MAX_BRIEF_CHARS <= 2000
    assert cc._MAX_SYSTEM_CHARS <= 1500


def test_brief_is_clipped_to_its_cap() -> None:
    assert len(cc._clip("x" * 9999, cc._MAX_BRIEF_CHARS)) <= cc._MAX_BRIEF_CHARS + 1


# ── Layer 3: agent lookups must never be able to hurt ────────────────────────

def test_a_missing_agent_contributes_nothing(monkeypatch) -> None:
    """call_agent raising (unregistered agent, connector down) must not fail the
    pack — that section is just absent."""
    async def boom(*_a, **_k):
        raise RuntimeError("no such agent")

    monkeypatch.setattr("acb_skills.call_agent", boom, raising=False)
    label, body = asyncio.run(cc._ask_agent("tasks", "projects-assistant", "q"))
    assert (label, body) == ("tasks", "")


def test_an_agent_saying_NONE_is_dropped(monkeypatch) -> None:
    """Agents are told to answer NONE rather than narrate an empty result —
    otherwise "I couldn't find anything" would eat prompt budget every meeting."""
    async def none(*_a, **_k):
        return "NONE"

    monkeypatch.setattr("acb_skills.call_agent", none, raising=False)
    assert asyncio.run(cc._ask_agent("crm", "a", "q"))[1] == ""


def test_an_agents_answer_is_clipped(monkeypatch) -> None:
    async def chatty(*_a, **_k):
        return "detail " * 5000

    monkeypatch.setattr("acb_skills.call_agent", chatty, raising=False)
    _, body = asyncio.run(cc._ask_agent("crm", "a", "q"))
    assert 0 < len(body) <= cc._MAX_SYSTEM_CHARS + 1


def test_no_attendees_means_no_agent_fan_out() -> None:
    """Without people to ask about, the lookups would burn tokens for nothing."""
    assert asyncio.run(cc._system_context([])) == {}


def test_agent_queries_ask_the_registered_agents() -> None:
    agents = {agent for _label, agent, _p in cc._AGENT_QUERIES}
    # One task store (D52 to D54). task-manager is no specialist (D84, D92).
    assert agents == {"projects-assistant"}
    assert {agent for _label, agent in cc._CONSULT_AGENTS} == {"projects-assistant"}
    for _label, _agent, prompt in cc._AGENT_QUERIES:
        assert "{people}" in prompt, "query must be scoped to the attendees"
        assert "NONE" in prompt, "must define the empty answer"


def test_the_copilot_fan_out_names_no_crm_agent() -> None:
    """WS-53 CRM-C7: ``call_agent`` here runs with no member, and a CRM tool
    refuses such a run. A CRM row would put a refusal in the prompt."""
    rows = [(label, agent) for label, agent, _p in cc._AGENT_QUERIES]
    rows += list(cc._CONSULT_AGENTS)
    assert rows, "the fan-out lost every row"
    for label, agent in rows:
        assert "crm" not in label.lower(), (label, agent)
        assert "crm" not in agent.lower(), (label, agent)
        assert "sales" not in agent.lower(), (label, agent)


# ── cache ────────────────────────────────────────────────────────────────────

def test_pack_is_cached_and_forgettable() -> None:
    mid = "ctx-cache"
    # Task 3966: the key holds the bound tenant. No tenant is bound here.
    cc._CACHE[("", mid)] = cc.ContextPack(brief="cached")
    assert asyncio.run(cc.get(mid, db=object())).brief == "cached"
    cc.forget(mid)
    assert ("", mid) not in cc._CACHE


# ── the route answer (task 5061) ─────────────────────────────────────────────

def _route_answer(monkeypatch, pack: cc.ContextPack) -> dict:
    """Run ``get_context`` with a fake session and a fake pack."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _session():
        yield object()

    async def _owned(*_a, **_kw):
        return object()

    async def _get(meeting_id, *, deep=False, db=None):
        return pack

    monkeypatch.setattr(cc, "_tenant_session", _session)
    monkeypatch.setattr(cc, "load_owned_meeting", _owned)
    monkeypatch.setattr(cc, "get", _get)
    user = type("U", (), {"email": "o@c.test"})()
    return asyncio.run(cc.get_context("m1", user=user))


def test_the_route_answers_failed_for_a_failed_build(monkeypatch) -> None:
    got = _route_answer(monkeypatch, cc.ContextPack(failed=True))
    assert got["failed"] is True
    assert got["is_empty"] is True


def test_the_route_answers_not_failed_for_a_real_pack(monkeypatch) -> None:
    got = _route_answer(monkeypatch, cc.ContextPack(brief="b"))
    assert got["failed"] is False
    assert got["is_empty"] is False


# ── RSA-3 row B (task 4551): the one assistant answers, with read tools only ─

_ORG = "0a0a0a0a-0000-4000-8000-0000000000d4"


def _paths(monkeypatch, orgs: str, unavailable: bool = False) -> list[tuple]:
    from acb_common import get_settings
    from acb_common.db import current_tenant
    from orchestrator import consult as one

    seen: list[tuple] = []

    async def specialist(agent, _prompt):
        seen.append(("specialist", agent))
        return "old"

    async def ask(slugs, _question, *, member):
        seen.append(("consult", tuple(slugs), member, current_tenant()))
        if unavailable:
            raise one.ConsultUnavailable("covered")
        return "new"

    monkeypatch.setattr("acb_skills.call_agent", specialist, raising=False)
    monkeypatch.setattr(one, "run_consult", ask)
    monkeypatch.setattr(get_settings(), "specialists_retired_orgs", orgs)
    return seen


def test_both_lookups_ask_as_the_owner_in_the_org_of_the_meeting(monkeypatch) -> None:
    """The live loop holds no tenant. Mutation: bind none, name no owner, or keep
    ``call_agent`` with the flag on -> red."""
    from acb_common.db import current_tenant

    seen = _paths(monkeypatch, _ORG)
    assert asyncio.run(cc.consult("Which tasks?", _ORG, "jane@acme.test")) == {"tasks": "new"}
    assert asyncio.run(cc._system_context(["Priya"], _ORG, "jane@acme.test")) == {"tasks": "new"}
    assert seen == [("consult", ("projects",), "jane@acme.test", _ORG)] * 2
    assert current_tenant() is None, "the bind ends with the lookup"
    assert {agent for _l, agent in cc._CONSULT_AGENTS} <= set(cc._PACK_OF)


def test_the_specialist_answers_with_the_flag_off(monkeypatch) -> None:
    seen = _paths(monkeypatch, "")
    assert asyncio.run(cc.consult("Which tasks?", _ORG, "jane@acme.test")) == {"tasks": "old"}
    assert seen == [("specialist", "projects-assistant")]


def test_a_lookup_with_no_consult_gives_no_answer(monkeypatch) -> None:
    """A run that cannot start, and a meeting with no owner, that each member may open.
    Mutation: fall back to ``call_agent`` -> it reads as the member of the request, or it
    puts a refusal into the prompt -> red."""
    seen = _paths(monkeypatch, _ORG, unavailable=True)
    assert asyncio.run(cc.consult("Which tasks?", _ORG, "jane@acme.test")) == {}
    assert asyncio.run(cc.consult("Which tasks?", _ORG, "")) == {}
    assert [s[0] for s in seen] == ["consult"]


def test_a_covered_organization_keeps_the_specialist(monkeypatch) -> None:
    """Row K. Mutation: drop the cover from ``consult.org_retired`` -> red."""
    from orchestrator import _tool_injection as ti

    seen = _paths(monkeypatch, _ORG, unavailable=True)
    monkeypatch.setattr(ti, "_run_covered", lambda *_a: True)
    assert asyncio.run(cc.consult("Which tasks?", _ORG, "jane@acme.test")) == {"tasks": "old"}
    assert asyncio.run(cc.consult("Which tasks?", _ORG, "")) == {"tasks": "old"}
    assert [s[0] for s in seen] == ["consult", "specialist", "specialist"]


def test_the_owner_is_no_part_of_the_prompt() -> None:
    pack = cc.ContextPack(brief="x", org=_ORG, owner="jane@acme.test")
    assert "jane@acme.test" not in pack.as_prompt() and _ORG not in pack.as_prompt()


def test_the_tenant_leaves_with_the_lookup(monkeypatch) -> None:
    """``consult`` runs each lookup in a task of its own, so only a direct call shows
    a bind that stays. Mutation: drop ``release_tenant`` of ``_lookup`` -> red."""
    from acb_common.db import current_tenant

    async def after(unavailable: bool) -> object:
        _paths(monkeypatch, _ORG, unavailable=unavailable)
        await cc._lookup("projects-assistant", "Which tasks?", _ORG, "jane@acme.test")
        return current_tenant()

    assert asyncio.run(after(False)) is None
    assert asyncio.run(after(True)) is None, "also after a refusal"


def test_the_pack_takes_the_org_and_the_owner_from_the_row() -> None:
    """Mutation: set no owner or no org in ``_local_context`` -> red."""
    from types import SimpleNamespace

    from acb_common.db import bind_tenant, release_tenant

    row = SimpleNamespace(title="t", attendees=[], copilot_brief="b",
                          owner_email="jane@acme.test")

    class _Db:
        async def execute(self, *_a, **_kw):
            return SimpleNamespace(fetchone=lambda: row)

    async def read() -> cc.ContextPack:
        token = bind_tenant(_ORG)
        try:
            return await cc._local_context(_Db(), "m")
        finally:
            release_tenant(token)

    pack = asyncio.run(read())
    assert (pack.org, pack.owner) == (_ORG, "jane@acme.test")


def test_the_copilot_hands_both_lookups_the_org_and_the_owner(monkeypatch) -> None:
    """The real ``_read_start`` and the real ``_run``, with one window that asks.
    Mutation: call ``_system_context`` or ``consult`` with no org and owner -> red."""
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from gateway.routes.notes import copilot, copilot_agenda, live, live_transcript
    from gateway.routes.notes import settings as notes_settings

    pack = cc.ContextPack(brief="b", attendees=["Priya"], org=_ORG, owner="jane@acme.test")
    cfg = SimpleNamespace(copilot_sensitivity="normal")
    seen: list[tuple] = []

    def gives(value):
        async def fn(*_a, **_kw):
            return value
        return fn

    @asynccontextmanager
    async def session():
        yield object()

    async def fan_out(people, *meeting):
        seen.append(("fan-out", tuple(people), *meeting))
        return {"tasks": "one"}

    async def consult(question, *meeting):
        seen.append(("consult", question, *meeting))
        return {}

    async def transcript(_mid):
        yield {"text": "x"}

    window = SimpleNamespace(text="What is open for Priya?")
    monkeypatch.setattr(live, "job_meeting_org", gives(_ORG))
    monkeypatch.setattr(copilot, "_tenant_session", session)
    monkeypatch.setattr(copilot, "_deep_context", gives(True))
    monkeypatch.setattr(notes_settings, "load_for_meeting_strict", gives((cfg, None)))
    monkeypatch.setattr(notes_settings, "effective_instructions", lambda *_a: "")
    monkeypatch.setattr(copilot_agenda, "get_agenda_strict", gives([]))
    monkeypatch.setattr(cc, "get", gives(pack))
    monkeypatch.setattr(cc, "_system_context", fan_out)
    monkeypatch.setattr(cc, "consult", consult)
    monkeypatch.setattr(live_transcript, "subscribe", transcript)
    monkeypatch.setattr(copilot, "Windower", lambda: SimpleNamespace(push=lambda _s: window))
    monkeypatch.setattr(copilot, "RollingState",
                        lambda: SimpleNamespace(note_window=lambda _w: None))
    monkeypatch.setattr(copilot, "gate", lambda *_a, **_kw: SimpleNamespace(consider=True))
    monkeypatch.setattr(copilot, "_decide", gives((True, "topic", "Which tasks?", 1)))
    monkeypatch.setattr(copilot, "_craft", gives((None, 0)), raising=False)
    mid = "cop-row-b"
    try:
        asyncio.run(copilot._run(mid))
    finally:
        copilot._BUSES.pop(mid, None)
    assert seen == [("fan-out", ("Priya",), _ORG, "jane@acme.test"),
                    ("consult", "Which tasks?", _ORG, "jane@acme.test")]
