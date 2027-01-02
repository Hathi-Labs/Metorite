"""EM-T5b-1: the email triage questions, rebuilt to the System One conventions.

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.8 ("EM-T5b-1 —
the questions, rebuilt, in shadow"), and the "Question conventions" table of
``project-docs/specs/customer_console.md`` §6A.14. One test, or one
parametrised test, for each "Done when" line, plus the fences the audit asked
for: the persona strings, the key names in the instructions, the 16-question
split and the Console validator.

The rules these pin:

- The rule match asks ONE BOOLEAN for each candidate, a choice ``conv`` over
  the conversation rules, and a choice ``best`` that only ranks.
- A state is an object of FACTS. It holds no persona, no command and no
  question. The rubric is in the criteria and the instructions.
- No instruction names an option key, because the model never sees one.
- Every request passes the Console's own validator, because a refused
  request is a lost decision.
- The log holds keys, numbers and the message id, never tenant text.

Everything stays in SHADOW: the old LLM answer is the one acted on. Every
test uses a FAKE ``acb_llm.decide``. No test reaches a network.
"""
from __future__ import annotations

import ast
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import acb_llm as decide_mod
import pytest
import structlog
from acb_common import get_settings
from acb_common._log import clear_run_context, run_context_scope
from acb_common.db import bind_tenant, release_tenant
from gateway import decide_features as df
from gateway.routes.email.automation import cleanup as cln
from gateway.routes.email.automation import engine as eng
from gateway.routes.email.automation import learning as lrn
from gateway.routes.email.automation import replyzero as rz
from gateway.routes.email.automation import rules as rules_mod
from gateway.routes.email.automation import senders as snd

from tests.unit._cold_gate import cold_gate

ORG = "11111111-1111-1111-1111-111111111111"
ACC = "acc-questions-1"
MID = "msg-777"

ROOT = Path(__file__).resolve().parents[2]
AUTOMATION = ROOT / "apps/services/gateway/gateway/routes/email/automation"

# Tenant text. None of it may reach a decide.* log record.
SECRET_SUBJECT = "SECRET-SUBJECT-quarterly-pricing"
SECRET_BODY = "SECRET-BODY-please-send-the-quote"
SECRET_SENDER = "secret.sender@vendor.example"
SECRET_RULE = "SECRET-RULE-Newsletter"
SECRET_ABOUT = "SECRET-ABOUT-head-of-procurement"
SECRET_OWNER = "secret.owner@acme.example"

#: Strings of the old prompts that make a state a command, not facts.
PERSONA = ("You are", "Respond", "Determine", "Choose", "acting on behalf")

#: What no instructions text may name (§10.4.8 "The instructions", A2).
KEYS = ("REPLY", "AWAITING_REPLY", "DONE", "FYI", "r0", "none")

EMAIL = {
    "from": SECRET_SENDER, "from_name": "Vendor", "to": SECRET_OWNER,
    "cc": "", "subject": SECRET_SUBJECT, "body": SECRET_BODY,
    "self": SECRET_OWNER, "self_name": "Owner", "about": SECRET_ABOUT,
    "date": "2026-10-02T09:00:00+00:00", "sender_scope": "external",
    "recipient_role": "direct", "attachments": "",
}


# ── Rule fixtures ───────────────────────────────────────────────────────────


def _presets() -> list[dict[str, Any]]:
    """The 10 preset rules, as `_load_rules` returns them, with the Outlook
    actions (a cleanup rule moves mail there)."""
    return [
        {"id": f"p{i}", "name": p["name"], "instructions": p["instructions"],
         "system_type": None, "enabled": True,
         "actions": rules_mod._actions_for_preset(p, "microsoft")}
        for i, p in enumerate(rules_mod._PRESET_RULES)
    ]


def _cleanup(n: int, text: str = "x") -> list[dict[str, Any]]:
    return [{"id": f"c{i}", "name": f"Cleanup {i}", "instructions": text,
             "system_type": None, "actions": [{"type": "LABEL"}]}
            for i in range(n)]


def _conversation() -> list[dict[str, Any]]:
    return [{"id": f"v{i}", "name": n, "instructions": "conversation",
             "system_type": k, "actions": [{"type": "LABEL"}]}
            for i, (n, k) in enumerate([
                ("Needs Reply", "REPLY"), ("Awaiting Reply", "AWAITING_REPLY"),
                ("Done", "DONE"), ("FYI", "FYI")])]


def _questions(requests: list[tuple[Any, dict[str, Any]]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for _state, questions in requests:
        out.update(questions)
    return out


# ── The fake `decide` ───────────────────────────────────────────────────────


class FakeDecide:
    """Records each call. A boolean answers ``p`` (or ``by_key[qid]``). A
    choice answers ``choices[qid]``, else ``none`` when it is an option."""

    def __init__(self, *, p: float = 0.0, by_key: dict[str, float] | None = None,
                 choices: dict[str, str] | None = None,
                 raises: BaseException | None = None,
                 barrier: int = 0) -> None:
        self.calls: list[dict[str, Any]] = []
        self.events: list[str] = []
        self.p = p
        self.by_key = by_key or {}
        self.choices = choices or {}
        self.raises = raises
        self.barrier = barrier
        self._all_started = asyncio.Event()

    async def __call__(self, state, questions, **kwargs):
        self.calls.append({"state": state, "questions": questions, **kwargs})
        number = len(self.calls)
        self.events.append("start")
        if self.barrier:
            if len(self.calls) >= self.barrier:
                self._all_started.set()
            # In sequence, the first call waits here for ever and the bound
            # turns it into a timeout. Only calls that run at the same time
            # all pass.
            await asyncio.wait_for(self._all_started.wait(), timeout=2.0)
        self.events.append("end")
        if self.raises is not None:
            raise self.raises
        answers: dict[str, Any] = {}
        for qid, q in questions.items():
            if q.type == "boolean":
                answers[qid] = decide_mod.BooleanAnswer(
                    probability=self.by_key.get(qid, self.p))
            else:
                keys = list(q.criteria)
                choice = self.choices.get(qid) or ("none" if "none" in keys else keys[-1])
                answers[qid] = decide_mod.ChoiceAnswer(
                    choice=choice,
                    probabilities=MappingProxyType(
                        {k: (0.8 if k == choice else 0.2 / max(1, len(keys) - 1))
                         for k in keys}),
                    confidence=0.6,
                )
        return decide_mod.Decision(
            answers=MappingProxyType(answers), request_id=f"req-{number}")


def _decision(by_key: dict[str, float] | None = None,
              choices: dict[str, str] | None = None) -> Any:
    """A merged `Decision` for `_read_rule_match`, built by hand."""
    answers: dict[str, Any] = {k: decide_mod.BooleanAnswer(probability=v)
                               for k, v in (by_key or {}).items()}
    for qid, key in (choices or {}).items():
        answers[qid] = decide_mod.ChoiceAnswer(
            choice=key, probabilities=MappingProxyType({key: 0.9}), confidence=0.7)
    return decide_mod.Decision(answers=MappingProxyType(answers), request_id="req-x")


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("DECIDE_FEATURE_MODES", "")
    monkeypatch.setenv("DECIDE_FEATURE_ORGS", "")
    _clear_caches()
    with run_context_scope():
        clear_run_context()
        yield
    monkeypatch.undo()
    _clear_caches()


def _clear_caches() -> None:
    get_settings.cache_clear()
    df._parse_modes.cache_clear()
    df._parse_orgs.cache_clear()


@pytest.fixture()
def tenant():
    token = bind_tenant(ORG)
    yield ORG
    release_tenant(token)


def _modes(monkeypatch, modes: str, orgs: str = ORG) -> None:
    monkeypatch.setenv("DECIDE_FEATURE_MODES", modes)
    monkeypatch.setenv("DECIDE_FEATURE_ORGS", orgs)
    _clear_caches()


def _fake(monkeypatch, **kw) -> FakeDecide:
    fake = FakeDecide(**kw)
    monkeypatch.setattr(decide_mod, "decide", fake)
    return fake


def _llm(monkeypatch, module, data: Any) -> None:
    async def fake(model, messages, **kw):
        return data, "{}", model

    monkeypatch.setattr(module, "_llm_json", fake)


def _records(caps, event: str) -> list[dict[str, Any]]:
    return [c for c in caps if c.get("event") == event]


ALL_SHADOW = ",".join(f"{f}=shadow" for f in df.FEATURES)

#: The thread as facts, the other party last.
THREAD = [
    {"side": "owner", "from": "Owner", "to": "", "cc": "", "owner_cc_only": False,
     "date": "", "subject": SECRET_SUBJECT, "attachments": "",
     "body": "Can you send the quote?"},
    {"side": "other_party", "from": SECRET_SENDER, "to": SECRET_OWNER, "cc": "",
     "owner_cc_only": False, "date": "", "subject": SECRET_SUBJECT,
     "attachments": "", "body": SECRET_BODY},
]


def _pin_rows(n: int = 4, subject: str = SECRET_SUBJECT,
              snippet: str = SECRET_BODY) -> list[Any]:
    return [SimpleNamespace(subject=subject, snippet=snippet)] * n


def _pin_db(rows: list[Any] | None = None) -> AsyncMock:
    db = AsyncMock()
    db.execute.return_value = MagicMock(
        fetchall=MagicMock(return_value=rows if rows is not None else _pin_rows()))
    return db


# The five call sites of the four features, each with an old LLM fake.


async def _cold(monkeypatch, message_id: str | None = MID):
    _llm(monkeypatch, snd, {"cold": True, "reason": "r"})
    return await snd._llm_is_cold(
        EMAIL, blocker="LABEL", account_id=ACC, message_id=message_id)


async def confirm_pin(db: Any, account_id: str, sender: str, rule: dict[str, Any],
                      *, message_id: str | None = None) -> bool:
    """The read and the ask of the sender pin in one call, for the suites that
    judge the verdict. The product keeps the two apart, because no session may
    be open during the ask (``test_email_sender_pin_split.py``)."""
    samples = await lrn._read_pin_samples(db, account_id, sender)
    if samples is None:
        return False
    rows, member = samples
    return await lrn._ai_confirms_sender_pattern(
        account_id, sender, rule, rows, message_id=message_id, member=member)


async def _pin(monkeypatch, message_id: str | None = MID):
    _llm(monkeypatch, lrn, {"always": True, "why": "w"})
    rule = {"id": "1", "name": SECRET_RULE, "instructions": "newsletters"}
    return await confirm_pin(
        _pin_db(), ACC, SECRET_SENDER, rule, message_id=message_id)


async def _status(monkeypatch, message_id: str | None = MID):
    _llm(monkeypatch, rz, {"status": "REPLY", "rationale": "x"})
    return await rz._llm_determine_thread_status(
        "thread", SECRET_OWNER, SECRET_ABOUT, user_sent_last=False,
        account_id=ACC, thread_messages=THREAD, message_id=message_id)


_RULES = [{"id": "1", "name": SECRET_RULE, "instructions": "newsletters",
           "actions": [{"type": "LABEL"}]},
          {"id": "2", "name": "Receipt", "instructions": "receipts",
           "actions": [{"type": "LABEL"}]}]


async def _rule(monkeypatch, message_id: str | None = MID):
    _llm(monkeypatch, eng, {"index": 0, "reason": "x"})
    return await eng._llm_pick_rule(
        EMAIL, _RULES, account_id=ACC, message_id=message_id,
        history=[{"rule": SECRET_RULE, "count": 2}])


async def _rules_multi(monkeypatch, message_id: str | None = MID):
    _llm(monkeypatch, eng, {"matches": [{"index": 0, "reason": "x", "primary": True}]})
    return await eng._llm_pick_rules(
        EMAIL, _RULES, account_id=ACC, message_id=message_id)


SITES = (_cold, _pin, _status, _rule, _rules_multi)


# ── Done when: every mode off → zero calls on all four features ─────────────


async def test_every_mode_off_makes_zero_calls_on_all_four_features(
    monkeypatch, tenant
) -> None:
    fake = _fake(monkeypatch, p=0.9)
    for site in SITES:
        await site(monkeypatch)
    assert fake.calls == []
    # EM-T14b-0 added the Insights screen, which is not a triage site. WN-5 added
    # the notice question, which is not one either.
    assert set(df.FEATURES) == {
        "email.cold_check", "email.sender_pin", "email.thread_status",
        "email.rule_match", "email.insights_screen",
        "email.notify"}


# ── Done when: the old name resolves to off and is refused ──────────────────


async def test_the_old_rule_pick_name_resolves_to_off_and_is_refused(
    monkeypatch, tenant
) -> None:
    with structlog.testing.capture_logs() as caps:
        _modes(monkeypatch, "email.rule_pick=shadow", ORG)
        assert df.mode_for("email.rule_pick") == "off"
        assert df.mode_for("email.rule_match") == "off"
    fake = _fake(monkeypatch)
    await _rule(monkeypatch)
    assert fake.calls == []
    rec = _records(caps, "decide.mode_refused")
    assert rec and rec[0]["decide_feature"] == "email.rule_pick"
    assert rec[0]["decide_reason"] == "unknown"


# ── Done when: the 10 presets → 6 booleans, conv 5, best 11, one request ────


def test_the_ten_presets_ask_one_request_of_six_booleans_conv_and_best() -> None:
    requests = eng._rule_match_requests(EMAIL, _presets())
    assert len(requests) == 1
    (_state, questions), = requests
    booleans = [k for k, q in questions.items() if q.type == "boolean"]
    assert len(booleans) == 6
    assert list(questions["conv"].criteria) == ["r0", "r1", "r2", "r3", "none"]
    assert len(questions["best"].criteria) == 11
    assert list(questions["best"].criteria)[-1] == "none"
    assert questions["conv"].type == questions["best"].type == "choice"


# ── Done when: 20 cleanup rules → 2 requests, both at the same time ─────────


def test_twenty_cleanup_rules_split_into_two_requests_with_best_first() -> None:
    requests = eng._rule_match_requests(EMAIL, _cleanup(20))
    assert [len(q) for _s, q in requests] == [16, 5]
    assert "best" in requests[0][1]
    assert all("best" not in q for _s, q in requests[1:])


def test_conv_and_best_both_ride_in_the_first_request() -> None:
    requests = eng._rule_match_requests(EMAIL, _conversation() + _cleanup(20))
    assert [len(q) for _s, q in requests] == [16, 6]
    assert {"conv", "best"} <= set(requests[0][1])
    assert all(len(q) <= df.QUESTION_LIMIT for _s, q in requests)
    # One state for every request of the email.
    assert all(s is requests[0][0] for s, _q in requests)


async def test_the_two_requests_run_at_the_same_time(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    fake = _fake(monkeypatch, barrier=2)
    _llm(monkeypatch, eng, {"index": 0, "reason": "x"})
    with structlog.testing.capture_logs() as caps:
        await eng._llm_pick_rule(EMAIL, _cleanup(20), account_id=ACC, message_id=MID)
    assert len(fake.calls) == 2
    assert fake.events == ["start", "start", "end", "end"]
    rec = _records(caps, "decide.shadow")
    assert len(rec) == 1
    assert rec[0]["requests"] == 2 and rec[0]["questions"] == 21
    assert rec[0]["request_ids"] == ["req-1", "req-2"]


async def test_one_failed_request_means_no_decision(monkeypatch, tenant) -> None:
    """§10.4.8 item 7: a partial set of answers is not a decision."""
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    calls: list[int] = []

    async def half(state, questions, **kw):
        calls.append(1)
        if len(calls) == 2:
            raise decide_mod.DecideUnavailable("HTTP 503")
        return decide_mod.Decision(answers=MappingProxyType({
            k: (decide_mod.BooleanAnswer(probability=0.9) if q.type == "boolean"
                else decide_mod.ChoiceAnswer(choice="none", probabilities={}, confidence=None))
            for k, q in questions.items()}), request_id="r")

    monkeypatch.setattr(decide_mod, "decide", half)
    _llm(monkeypatch, eng, {"index": 0, "reason": "x"})
    with structlog.testing.capture_logs() as caps:
        out = await eng._llm_pick_rule(EMAIL, _cleanup(20), account_id=ACC, message_id=MID)
    assert out == {"index": 0, "reason": "x"}
    assert _records(caps, "decide.shadow") == []
    rec = _records(caps, "decide.fallback")
    assert len(rec) == 1 and rec[0]["decide_reason"] == "HTTP 503"
    assert rec[0]["message_id"] == MID


# ── Done when: every request passes the Console's own validator ────────────


def _long_email() -> dict[str, str]:
    return {**EMAIL, "body": "b" * 20_000, "about": "a" * 5_000,
            "to": "t" * 10_000, "cc": "c" * 10_000, "subject": "s" * 3_000,
            "attachments": "f" * 3_000, "from_name": "n" * 1_000}


def _refusal(state: Any, questions: dict[str, Any]) -> str | None:
    from customer_console.decide import DecideRequest, decide_refusal

    req = DecideRequest(tier="tier-decide", state=state, questions={
        qid: {"type": q.type, "instructions": q.instructions,
              "criteria": dict(q.criteria)}
        for qid, q in questions.items()})
    return decide_refusal(req)


@pytest.mark.parametrize("n", [1, 15, 16, 17, 254, 255, 300])
def test_every_rule_match_request_passes_the_console_validator(n) -> None:
    rules = (_conversation() + _cleanup(n - 4, "y" * 2_000)) if n >= 4 else _cleanup(n, "y" * 2_000)
    guidance = {"": [f"account-wide correction {i} " + "g" * 200 for i in range(50)]}
    history = [{"rule": "r" * 500, "count": 9}] * 5
    requests = eng._rule_match_requests(_long_email(), rules, guidance, history)
    asked = _questions(requests)
    assert len([q for q in asked.values() if q.type == "boolean"]) + (
        len(asked["conv"].criteria) - 1 if "conv" in asked else 0) == n
    for state, questions in requests:
        assert len(questions) <= df.QUESTION_LIMIT
        assert _refusal(state, questions) is None


def test_a_long_rule_many_corrections_and_a_long_body_pass_the_validator() -> None:
    rules = [{"id": "1", "name": "Long", "instructions": "y" * 10_000,
              "actions": [{"type": "MOVE_FOLDER"}]}, *_cleanup(3)]
    guidance = {"": [f"note {i} " + "g" * 300 for i in range(50)],
                "1": [f"rule note {i} " + "h" * 300 for i in range(50)]}
    for state, questions in eng._rule_match_requests(_long_email(), rules, guidance):
        assert _refusal(state, questions) is None


def test_the_other_three_questions_pass_the_validator() -> None:
    long_thread = [{**THREAD[1], "body": "b" * 1_500, "to": "t" * 1_000}] * 50
    block = "\n\nCORRECTIONS:\n" + "\n".join(f"- note {i} " + "g" * 300 for i in range(50))
    requests = [
        snd._cold_question(_long_email()),
        lrn._sender_pin_question(
            "x" * 400 + "@gmail.com", {"name": "N" * 500, "instructions": "y" * 10_000},
            _pin_rows(10, "s" * 1_000, "p" * 1_000)),
        rz._status_question(long_thread, SECRET_OWNER, "a" * 5_000,
                            user_sent_last=False, corrections=block),
    ]
    for state, questions in requests:
        assert _refusal(state, questions) is None


# ── Done when: above 254 candidates, no `best` ──────────────────────────────


@pytest.mark.parametrize(("n", "has_best"), [(1, False), (2, True), (254, True),
                                             (255, False), (300, False)])
def test_best_runs_only_for_two_to_254_candidates(n, has_best) -> None:
    asked = _questions(eng._rule_match_requests(EMAIL, _cleanup(n)))
    assert ("best" in asked) is has_best
    if has_best:
        assert len(asked["best"].criteria) == n + 1


# ── Done when: each state is an object of facts, no persona ────────────────


def _all_states() -> dict[str, dict[str, Any]]:
    rule_state = eng._rule_match_requests(EMAIL, _presets())[0][0]
    cold_state = snd._cold_question(EMAIL)[0]
    status_state = rz._status_question(
        THREAD, SECRET_OWNER, SECRET_ABOUT, user_sent_last=False)[0]
    pin_state = lrn._sender_pin_question(
        SECRET_SENDER, {"name": SECRET_RULE, "instructions": "newsletters"},
        _pin_rows())[0]
    return {"rule": rule_state, "cold": cold_state, "status": status_state,
            "pin": pin_state}


def test_no_state_holds_a_persona_a_command_or_a_question() -> None:
    for name, state in _all_states().items():
        assert isinstance(state, dict), name
        text = json.dumps(state)
        for persona in PERSONA:
            assert persona not in text, (name, persona)


def test_each_state_has_the_listed_keys() -> None:
    states = _all_states()
    assert set(states["rule"]) == {"email", "direction", "mailbox_owner", "sender_history"}
    assert set(states["rule"]["email"]) == {
        "from", "to", "cc", "date", "subject", "attachments", "body"}
    assert set(states["rule"]["mailbox_owner"]) == {
        "address", "name", "recipient_role", "about"}
    assert set(states["cold"]) == {"email", "direction", "sender"}
    assert states["cold"]["sender"] == {"prior_contact": False}
    assert set(states["status"]) == {
        "thread", "earlier_messages_omitted", "last_message_side", "mailbox_owner"}
    assert set(states["status"]["thread"][0]) == {
        "side", "from", "to", "cc", "owner_cc_only", "date", "subject",
        "attachments", "body"}
    assert set(states["pin"]) == {"sender", "recent_messages"}
    assert set(states["pin"]["sender"]) == {
        "address", "domain", "public_mail_domain", "automated_local_part"}


@pytest.mark.parametrize(("scope", "direction"), [
    ("external", "received"), ("self", "sent_by_owner"),
    ("internal", "sent_by_owner_organisation"), ("", "received")])
def test_direction_maps_the_sender_scope(scope, direction) -> None:
    state = eng._rule_state({**EMAIL, "sender_scope": scope}, None)
    assert state["direction"] == direction


# ── Done when: the owner facts are in the state, corrections are not ───────


def test_the_rule_state_holds_the_owner_facts_and_no_correction() -> None:
    email = {**EMAIL, "recipient_role": "cc", "sender_scope": "internal"}
    guidance = {"": ["OLD NOTE outbound invoices", "NEW NOTE vendor digests"]}
    history = [{"rule": "Newsletter", "count": 4}, {"rule": "FYI", "count": 1}]
    requests = eng._rule_match_requests(email, _presets(), guidance, history)
    state = requests[0][0]
    assert state["mailbox_owner"]["about"] == SECRET_ABOUT
    assert state["mailbox_owner"]["recipient_role"] == "cc"
    assert state["direction"] == "sent_by_owner_organisation"
    assert state["sender_history"] == history
    text = json.dumps(state)
    assert "OLD NOTE" not in text and "NEW NOTE" not in text
    for qid, question in _questions(requests).items():
        # The account-wide corrections, newest first, in every question.
        assert "- NEW NOTE vendor digests\n- OLD NOTE outbound invoices" \
            in question.instructions, qid


@pytest.mark.parametrize(("role", "fact"), [("direct", "to"), ("cc", "cc"), ("", "other")])
def test_recipient_role_maps_to_a_fact(role, fact) -> None:
    state = eng._rule_state({**EMAIL, "recipient_role": role}, None)
    assert state["mailbox_owner"]["recipient_role"] == fact


def test_the_corrections_are_clipped_to_1500_characters() -> None:
    guidance = {"": ["n" * 400] * 20}
    (_s, questions), = eng._rule_match_requests(EMAIL, _cleanup(2), guidance)
    for question in questions.values():
        tail = question.instructions.split(
            "Corrections from the user. They override the guidance:\n", 1)[1]
        assert len(tail) == df.CORRECTIONS_CLIP


# ── Done when: the rubric of `_CLASSIFIER_GUIDELINES` is in the instructions ─


def test_the_classifier_rubric_reaches_the_instructions() -> None:
    """Most specific wins, excludes, DIRECTION MATTERS, reply only when
    needed, and the CC role: each one is a guidance line now."""
    asked = _questions(eng._rule_match_requests(EMAIL, _presets()))
    rule_q = asked["r4"].instructions
    for line in ("excludes some emails", "`direction` is not \"received\"",
                 "receipts, newsletters, marketing, cold outreach",
                 "asks the owner for a response",
                 "`mailbox_owner.recipient_role` is \"cc\"",
                 "`mailbox_owner.about`", "`sender_history` is a hint only"):
        assert line in rule_q, line
    best_q = asked["best"].instructions
    for line in ("most specific", "catch-all", "excludes some emails",
                 "`direction` is not \"received\"", "asks the owner for a response"):
        assert line in best_q, line
    conv_q = asked["conv"].instructions
    for line in ("part of an exchange", "one-way mail",
                 "`direction` is not \"received\"", "asks the owner for a response"):
        assert line in conv_q, line
    assert asked["r4"].criteria["false"] == eng._RULE_FALSE


def test_each_boolean_criterion_holds_the_rule_and_its_corrections() -> None:
    rules = _cleanup(2)
    guidance = {"c1": ["Vendor digests belong here."]}
    asked = _questions(eng._rule_match_requests(EMAIL, rules, guidance))
    assert asked["r1"].criteria["true"] == (
        "Cleanup 1: x\n- correction from the user: Vendor digests belong here.")
    assert asked["best"].criteria["r1"] == asked["r1"].criteria["true"]


# ── Done when: `_read_rule_match` ──────────────────────────────────────────


def test_probabilities_of_0_7_and_0_2_match_r0_only() -> None:
    match = eng._read_rule_match(_decision({"r0": 0.7, "r1": 0.2}, {"best": "none"}),
                                 _cleanup(2))
    assert match.matched == (0,)
    assert match.main == 0


def test_a_best_answer_that_did_not_match_falls_to_the_highest_probability() -> None:
    match = eng._read_rule_match(
        _decision({"r0": 0.6, "r1": 0.9, "r2": 0.1}, {"best": "r2"}), _cleanup(3))
    assert match.matched == (0, 1)
    assert match.main == 1


def test_best_ranks_the_matched_rules() -> None:
    match = eng._read_rule_match(
        _decision({"r0": 0.6, "r1": 0.9}, {"best": "r0"}), _cleanup(2))
    assert match.main == 0


def test_a_tie_goes_to_the_canonical_order() -> None:
    match = eng._read_rule_match(
        _decision({"r0": 0.8, "r1": 0.8, "r2": 0.8}, {"best": "none"}), _cleanup(3))
    assert match.main == 0


def test_all_under_the_threshold_is_no_match_in_both_modes() -> None:
    match = eng._read_rule_match(
        _decision({"r0": 0.49, "r1": 0.1}, {"best": "r0"}), _cleanup(2))
    assert match.matched == () and match.main is None
    assert match.as_pick() is None
    assert match.as_picks() == []


@pytest.mark.parametrize(("action", "p", "matched"), [
    ("MOVE_FOLDER", 0.6, False), ("MOVE_FOLDER", 0.7, True),
    ("ARCHIVE", 0.69, False), ("TRASH", 0.6, False), ("MARK_SPAM", 0.6, False),
    ("LABEL", 0.5, True), ("LABEL", 0.49, False)])
def test_a_rule_that_moves_mail_needs_0_7(action, p, matched) -> None:
    rules = [{"id": "1", "name": "R", "instructions": "x",
              "actions": [{"type": "LABEL"}, {"type": action}]}]
    match = eng._read_rule_match(_decision({"r0": p}), rules)
    assert (match.matched == (0,)) is matched


def test_conv_matches_its_answer_unless_none() -> None:
    rules = _conversation() + _cleanup(1)
    hit = eng._read_rule_match(
        _decision({"r4": 0.1}, {"conv": "r1", "best": "none"}), rules)
    assert hit.matched == (1,) and hit.main == 1
    miss = eng._read_rule_match(
        _decision({"r4": 0.1}, {"conv": "none", "best": "r1"}), rules)
    assert miss.matched == ()


def test_the_return_shapes_and_the_reason() -> None:
    match = eng._read_rule_match(
        _decision({"r0": 0.834, "r1": 0.6}, {"best": "r1"}), _cleanup(2))
    assert match.as_pick() == {"index": 1, "reason": "Matched by AI (probability 0.60)."}
    assert match.as_picks() == [
        {"index": 0, "reason": "Matched by AI (probability 0.83).", "primary": False},
        {"index": 1, "reason": "Matched by AI (probability 0.60).", "primary": True},
    ]


# ── Done when: multi-rule runs in shadow, and the LLM answer stands ────────


async def test_multi_rule_in_shadow_makes_one_request_and_returns_the_llm_answer(
    monkeypatch, tenant
) -> None:
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    fake = _fake(monkeypatch, p=0.9, choices={"best": "r1"})
    with structlog.testing.capture_logs() as caps:
        out = await _rules_multi(monkeypatch)
    assert out == [{"index": 0, "reason": "x", "primary": True}]
    assert len(fake.calls) == 1
    rec = _records(caps, "decide.shadow")
    assert len(rec) == 1
    assert rec[0]["decide_feature"] == "email.rule_match"
    assert rec[0]["old_keys"] == ["r0"]
    assert rec[0]["matched"] == ["r0", "r1"]
    assert (rec[0]["old"], rec[0]["new"]) == ("r0", "r1")
    assert rec[0]["agree"] is False and rec[0]["agree_set"] is False


async def test_an_llm_outage_still_raises_in_multi_rule_shadow(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    _fake(monkeypatch, p=0.9)

    async def boom(*a, **kw):
        raise RuntimeError("gateway 502")

    monkeypatch.setattr(eng, "_llm_json", boom)
    with pytest.raises(eng.LLMUnavailable):
        await eng._llm_pick_rules(EMAIL, _RULES, account_id=ACC)


# ── Done when: no tenant text in a log line, and each holds message_id ─────


async def test_no_log_line_holds_tenant_text_and_each_holds_the_message_id(
    monkeypatch, tenant
) -> None:
    _modes(monkeypatch, ALL_SHADOW, ORG)
    _fake(monkeypatch, p=0.9)
    with structlog.testing.capture_logs() as caps:
        for site in SITES:
            await site(monkeypatch)
    _fake(monkeypatch, raises=decide_mod.DecideUnavailable("HTTP 503"))
    with structlog.testing.capture_logs() as down:
        for site in SITES:
            await site(monkeypatch)
    lines = [c for c in caps + down if c["event"].startswith("decide.")]
    assert len(_records(caps, "decide.shadow")) == len(SITES)
    assert len(_records(down, "decide.fallback")) == len(SITES)
    for line in lines:
        assert line["message_id"] == MID, line["event"]
    text = repr(lines)
    for secret in (SECRET_SUBJECT, SECRET_BODY, SECRET_SENDER, SECRET_RULE,
                   SECRET_ABOUT, SECRET_OWNER):
        assert secret not in text, secret


async def test_the_rule_log_holds_each_probability_under_its_key(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    _fake(monkeypatch, by_key={"r4": 0.81, "r5": 0.12}, choices={"conv": "r0", "best": "r4"})
    _llm(monkeypatch, eng, {"index": 4, "reason": "x"})
    with structlog.testing.capture_logs() as caps:
        await eng._llm_pick_rule(EMAIL, _presets(), account_id=ACC, message_id=MID)
    (rec,) = _records(caps, "decide.shadow")
    assert rec["p_r4"] == 0.81 and rec["p_r5"] == 0.12
    assert rec["conv"] == "r0" and rec["best"] == "r4"
    assert rec["conv_confidence"] == 0.6 and rec["conv_margin"] is not None
    assert rec["best_confidence"] == 0.6 and rec["best_margin"] is not None
    assert rec["matched"] == ["r0", "r4"] and rec["main"] == "r4"
    assert rec["p_old"] == 0.81 and rec["agree_main"] is True
    assert rec["rules"] == 10


# ── Done when: the thread status criteria copy the old rubric ──────────────


def test_the_status_criteria_copy_the_old_rubric() -> None:
    _state, questions = rz._status_question(
        THREAD, SECRET_OWNER, "", user_sent_last=False)
    criteria = questions["status"].criteria
    assert "promised a follow-up" in criteria["REPLY"]
    assert "the OTHER person's court" in criteria["AWAITING_REPLY"]
    assert "Taking ownership" in criteria["DONE"]
    assert "only on Cc" in criteria["FYI"]


@pytest.mark.parametrize(("user_sent_last", "side", "has_fyi"), [
    (False, "other_party", True), (True, "owner", False),
    (True, "owner_organisation", False)])
def test_fyi_is_an_option_only_when_the_other_party_sent_last(
    user_sent_last, side, has_fyi
) -> None:
    thread = [*THREAD[:1], {**THREAD[1], "side": side}]
    state, questions = rz._status_question(
        thread, SECRET_OWNER, "", user_sent_last=user_sent_last)
    assert state["last_message_side"] == side
    assert ("FYI" in questions["status"].criteria) is has_fyi


def test_the_thread_keeps_its_newest_messages_within_the_budget() -> None:
    thread = [{**THREAD[1], "body": f"{i} " + "b" * 1_400} for i in range(20)]
    state = rz._status_state(thread, SECRET_OWNER, "", user_sent_last=False)
    kept = state["thread"]
    assert kept[-1]["body"].startswith("19 ")
    assert sum(len(json.dumps(m)) for m in kept) <= rz._THREAD_PROMPT_BUDGET
    assert state["earlier_messages_omitted"] == 20 - len(kept) > 0


def test_a_plain_corrections_text_falls_back_to_its_lines_newest_first() -> None:
    block = ("\n\nCORRECTIONS THE USER HAS MADE BEFORE (these override your "
             "default reading):\n- First note.\n- [Reply] Second note.")
    assert rz._status_correction_notes(block) == ["[Reply] Second note.", "First note."]
    assert rz._status_correction_notes("") == []


def _guidance_env(monkeypatch, guidance: dict[str, list[str]],
                  rules: list[dict[str, Any]]) -> None:
    monkeypatch.setattr(eng, "_load_rule_guidance", AsyncMock(return_value=guidance))
    monkeypatch.setattr(rules_mod, "_load_rules", AsyncMock(return_value=rules))


_CONV_RULES = [
    {"id": "r-reply", "name": "Needs Reply", "system_type": None, "enabled": True},
    {"id": "r-fyi", "name": "FYI", "system_type": None, "enabled": True},
    {"id": "r-news", "name": "Newsletter", "system_type": None, "enabled": True},
]


async def test_the_old_block_text_does_not_change(monkeypatch) -> None:
    """The live prompt keeps its exact text: account-wide notes first, then
    each conversation-rule note with its `[<rule name>]` prefix."""
    _guidance_env(monkeypatch, {"": ["A1", "A2"], "r-fyi": ["F1"], "r-news": ["N1"]},
                  _CONV_RULES)
    block = await rz._status_corrections_block(AsyncMock(), ACC)
    assert block == ("\n\nCORRECTIONS THE USER HAS MADE BEFORE (these override "
                     "your default reading):\n- A1\n- A2\n- [FYI] F1")


async def test_the_status_notes_put_rule_notes_first_and_newest_first(monkeypatch) -> None:
    _guidance_env(monkeypatch, {"": ["A-old", "A-new"], "r-reply": ["R-old", "R-new"],
                                "r-fyi": ["F-only"]}, _CONV_RULES)
    block = await rz._status_corrections_block(AsyncMock(), ACC)
    assert rz._status_correction_notes(block) == [
        "R-new", "R-old", "F-only", "A-new", "A-old"]


async def test_the_newest_status_notes_survive_the_clip(monkeypatch) -> None:
    """The clip of 1500 characters cuts the end, so the oldest note goes."""
    notes = [f"NOTE-{i:02d} " + "x" * 290 for i in range(8)]  # NOTE-07 is newest
    _guidance_env(monkeypatch, {"": notes}, _CONV_RULES)
    block = await rz._status_corrections_block(AsyncMock(), ACC)
    _state, questions = rz._status_question(
        THREAD, SECRET_OWNER, "", user_sent_last=False, corrections=block)
    text = questions["status"].instructions
    assert "NOTE-07" in text and "NOTE-06" in text
    assert "NOTE-00" not in text


async def test_a_note_on_the_rule_named_fyi_names_no_key(monkeypatch) -> None:
    """The preset rule named "FYI" must not put that key into the decide
    instructions. The old prompt keeps its `[FYI]` prefix."""
    _guidance_env(monkeypatch, {"r-fyi": ["Supplier chasers want an answer."]},
                  _CONV_RULES)
    block = await rz._status_corrections_block(AsyncMock(), ACC)
    assert "[FYI] Supplier chasers want an answer." in block
    _state, questions = rz._status_question(
        THREAD, SECRET_OWNER, "", user_sent_last=False, corrections=block)
    text = questions["status"].instructions
    assert "Supplier chasers want an answer." in text
    for key in KEYS:
        assert key not in text, key


# ── Done when: no instructions text names an option key ────────────────────


def test_no_instructions_text_names_an_option_key() -> None:
    guidance = {"": ["Vendor digests count as newsletters."]}
    block = "\n\nCORRECTIONS:\n- Chasers from suppliers need an answer."
    questions: list[Any] = list(_questions(
        eng._rule_match_requests(EMAIL, _presets(), guidance)).values())
    questions += list(snd._cold_question(EMAIL)[1].values())
    questions += list(lrn._sender_pin_question(
        SECRET_SENDER, {"name": "Newsletter", "instructions": "x"}, _pin_rows())[1].values())
    for user_sent_last in (True, False):
        questions += list(rz._status_question(
            THREAD, SECRET_OWNER, "", user_sent_last=user_sent_last,
            corrections=block)[1].values())
    assert len(questions) >= 12
    for question in questions:
        for key in KEYS:
            assert key not in question.instructions, (key, question.instructions)


def test_each_instructions_text_is_a_question_then_guidance() -> None:
    asked = _questions(eng._rule_match_requests(EMAIL, _presets()))
    for qid, question in asked.items():
        first, second = question.instructions.split("\n")[:2]
        assert first.endswith("?"), qid
        assert second == "Guidance:", qid


# ── Done when: the pin state ───────────────────────────────────────────────


def test_the_pin_state_marks_a_public_mail_domain_from_the_shared_list() -> None:
    assert "gmail.com" in cln._SHARED_DOMAINS
    rule = {"name": SECRET_RULE, "instructions": "newsletters only"}
    state, questions = lrn._sender_pin_question("news@gmail.com", rule, _pin_rows())
    assert state["sender"] == {"address": "news@gmail.com", "domain": "gmail.com",
                               "public_mail_domain": True, "automated_local_part": True}
    other, _q = lrn._sender_pin_question("jo@acme-corp.example", rule, _pin_rows())
    assert other["sender"]["public_mail_domain"] is False
    assert other["sender"]["automated_local_part"] is False
    true = questions["always"].criteria["true"]
    assert SECRET_RULE in true and "newsletters only" in true
    assert true.startswith("Every message from this sender fits this rule.")
    text = json.dumps(state)
    assert SECRET_RULE not in text and "newsletters only" not in text


def test_the_pin_reads_the_lists_that_exist() -> None:
    """No fourth list of shared domains, and no second list of no-reply
    prefixes: the pin reads `cleanup._SHARED_DOMAINS` and
    `engine._NO_REPLY_PREFIXES` (§10.4.8 "State shapes", A9)."""
    src = (AUTOMATION / "learning.py").read_text(encoding="utf-8")
    assert "_SHARED_DOMAINS" in src and "_NO_REPLY_PREFIXES" in src
    assert '"gmail.com"' not in src.split("def _sender_pin_question", 1)[1]


# ── The message id reaches the log from each caller ────────────────────────


async def test_classify_matches_passes_the_row_id_and_the_sender_history(
    monkeypatch, tenant
) -> None:
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    fake = _fake(monkeypatch, p=0.9)
    _llm(monkeypatch, eng, {"index": 0, "reason": "x"})
    history = [{"rule": "Receipt", "count": 2}]
    monkeypatch.setattr(eng, "_load_rules", AsyncMock(return_value=[
        {**r, "enabled": True} for r in _RULES]))
    monkeypatch.setattr(eng, "_load_rule_patterns", AsyncMock(return_value={}))
    monkeypatch.setattr(eng, "_is_reply_candidate", AsyncMock(return_value=(True, "")))
    monkeypatch.setattr(eng, "_load_rule_guidance", AsyncMock(return_value={}))
    monkeypatch.setattr(eng, "_fetch_sender_history", AsyncMock(return_value=history))
    row = SimpleNamespace(id="msg-42", thread_id=None)
    with structlog.testing.capture_logs() as caps:
        await eng.classify_matches(AsyncMock(), ACC, row, EMAIL, resolve=False)
        await eng.classify_matches(AsyncMock(), ACC, row, EMAIL, multi_rule=True,
                                   resolve=False)
    recs = _records(caps, "decide.shadow")
    assert [r["message_id"] for r in recs] == ["msg-42", "msg-42"]
    assert all(c["state"]["sender_history"] == history for c in fake.calls)


async def test_recompute_thread_status_passes_the_messages_and_the_last_id(
    monkeypatch, tenant
) -> None:
    _modes(monkeypatch, "email.thread_status=shadow", ORG)
    fake = _fake(monkeypatch)
    _llm(monkeypatch, rz, {"status": "REPLY"})
    ctx = rz.ThreadContext(
        thread_id="t1", last_message_id="m9", last_message_at=None,
        our_side_last=False, has_external=True, thread_text="thread", messages=THREAD)
    monkeypatch.setattr(rz, "build_thread_context", AsyncMock(return_value=ctx))
    monkeypatch.setattr(rz, "_status_corrections_block", AsyncMock(return_value=""))
    monkeypatch.setattr(rz, "_upsert_thread_status", AsyncMock())
    # The thread has a participant outside the member's mailboxes, so the
    # status is asked (D-EM-27, EM-T8e-1 review round 1).
    monkeypatch.setattr(rz, "_thread_is_self_only", AsyncMock(return_value=False))
    with structlog.testing.capture_logs() as caps:
        await rz.recompute_thread_status(AsyncMock(), ACC, "t1", trigger="inbound")
    assert fake.calls[0]["state"]["thread"] == THREAD
    assert _records(caps, "decide.shadow")[0]["message_id"] == "m9"


async def test_the_resolver_passes_the_messages_and_the_row_id(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.thread_status=shadow", ORG)
    fake = _fake(monkeypatch)
    _llm(monkeypatch, rz, {"status": "DONE"})
    ctx = rz.ThreadContext(
        thread_id="t1", last_message_id="m9", last_message_at=None,
        our_side_last=False, has_external=True, thread_text="thread", messages=THREAD)
    monkeypatch.setattr(rz, "_thread_is_conversation", AsyncMock(return_value=True))
    monkeypatch.setattr(rz, "_load_assistant_about", AsyncMock(return_value=("", "")))
    monkeypatch.setattr(rz, "build_thread_context", AsyncMock(return_value=ctx))
    monkeypatch.setattr(rz, "_status_corrections_block", AsyncMock(return_value=""))
    monkeypatch.setattr(rz, "_conversation_rule_for_status", AsyncMock(return_value=None))
    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchone=MagicMock(
        return_value=SimpleNamespace(email_address=SECRET_OWNER)))
    with structlog.testing.capture_logs() as caps:
        await rz.resolve_conversation_status_matches(
            db, ACC, SimpleNamespace(id="msg-55", thread_id="t1"), [])
    assert fake.calls[0]["state"]["thread"] == THREAD
    assert _records(caps, "decide.shadow")[0]["message_id"] == "msg-55"


def _context_rows() -> list[Any]:
    return [
        SimpleNamespace(id="m1", from_address={"name": None, "email": None},
                        to_addresses=[], cc_addresses=[], subject=None,
                        body_text=None, snippet="first", folder="inbox", received_at=None),
        SimpleNamespace(id="m2", from_address={}, to_addresses=[], cc_addresses=[],
                        subject="s2", body_text="second", snippet="", folder="inbox",
                        received_at=None),
        SimpleNamespace(id="m3", from_address={"name": 123, "email": "x@other.com"},
                        to_addresses=[], cc_addresses=[], subject="s3",
                        body_text="third", snippet="", folder="inbox", received_at=None),
    ]


async def _context(monkeypatch, rows: list[Any]) -> Any:
    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchall=MagicMock(return_value=rows))
    monkeypatch.setattr(rz, "_attachment_summaries", AsyncMock(return_value={}))
    return await rz.build_thread_context(db, ACC, "t1", "me@acme.com",
                                         extra_domains=frozenset())


async def test_off_mode_builds_no_facts_and_the_same_context(monkeypatch, tenant) -> None:
    """In `off` the facts are not built at all, so the live context is the
    one the base built: the same text, and a name of None or no name at all
    raises nothing."""
    built: list[int] = []
    real = rz._thread_message

    def spy(*a, **kw):
        built.append(1)
        return real(*a, **kw)

    monkeypatch.setattr(rz, "_thread_message", spy)
    rows = _context_rows()
    ctx = await _context(monkeypatch, rows)
    assert ctx.messages == [] and built == []
    assert ctx.thread_text == "\n\n---\n\n".join(
        rz._fmt_thread_msg(r, "me@acme.com", frozenset(), "") for r in rows)
    assert ctx.thread_text.startswith("From: ?\n")


async def test_shadow_facts_take_a_name_of_none_or_not_text(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.thread_status=shadow", ORG)
    ctx = await _context(monkeypatch, _context_rows())
    assert [m["from"] for m in ctx.messages] == ["?", "?", "123"]
    assert ctx.messages[0]["subject"] == "" and ctx.messages[0]["body"] == "first"


async def test_a_facts_failure_never_breaks_the_status(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.thread_status=shadow", ORG)

    def boom(*a, **kw):
        raise TypeError("bad row")

    monkeypatch.setattr(rz, "_thread_message", boom)
    with structlog.testing.capture_logs() as caps:
        ctx = await _context(monkeypatch, _context_rows())
    assert ctx.messages == []
    assert ctx.thread_text.count("---") == 2
    assert _records(caps, "email.thread_facts_failed")


async def test_build_thread_context_builds_the_messages_as_facts(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.thread_status=shadow", ORG)
    rows = [
        SimpleNamespace(id="m1", from_address={"name": "Cust", "email": "cust@other.com"},
                        to_addresses=[{"email": "x@other.com"}],
                        cc_addresses=[{"email": "me@acme.com"}], subject="s1",
                        body_text="Please quote.", snippet="", folder="inbox",
                        received_at=None),
        SimpleNamespace(id="m2", from_address={"email": "sales@acme.com"},
                        to_addresses=[], cc_addresses=[], subject="s2",
                        body_text="On it.", snippet="", folder="inbox", received_at=None),
    ]
    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchall=MagicMock(return_value=rows))
    monkeypatch.setattr(rz, "_attachment_summaries", AsyncMock(return_value={}))
    ctx = await rz.build_thread_context(
        db, ACC, "t1", "me@acme.com", extra_domains=frozenset(),
        pending_reply=("Thanks, all set.", "Re: s2"))
    assert [m["side"] for m in ctx.messages] == ["other_party", "owner_organisation", "owner"]
    assert ctx.messages[0]["owner_cc_only"] is True
    assert ctx.messages[0]["cc"] == "me@acme.com"
    assert ctx.messages[1]["to"] == "" and ctx.messages[1]["owner_cc_only"] is False
    assert ctx.messages[2]["body"] == "Thanks, all set."
    assert ctx.our_side_last is True


async def test_the_cold_gate_passes_its_message_id(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.cold_check=shadow", ORG)
    fake = _fake(monkeypatch)
    _llm(monkeypatch, snd, {"cold": False})
    db = AsyncMock()
    db.execute.return_value = MagicMock(fetchone=MagicMock(return_value=None))
    with structlog.testing.capture_logs() as caps:
        await cold_gate(db, object(), ACC, "msg-5", "pm-5", EMAIL, "LABEL")
    assert len(fake.calls) == 1
    assert _records(caps, "decide.shadow")[0]["message_id"] == "msg-5"


# ── Fix round 1: the shadow log is not biased ──────────────────────────────


def _multi_compare(picks: list[dict[str, Any]]) -> Any:
    rules = _cleanup(3)
    decision = _decision({"r0": 0.9, "r1": 0.9, "r2": 0.9}, {"best": "r0"})
    return eng._rule_match_compare(rules, multi=True)(picks, decision)


@pytest.mark.parametrize(("picks", "old"), [
    # No primary: the live path sorts by the canonical order.
    ([{"index": 2, "primary": False}, {"index": 0, "primary": False}], "r0"),
    # Two primaries: both lead, in the canonical order.
    ([{"index": 2, "primary": True}, {"index": 1, "primary": True},
      {"index": 0, "primary": False}], "r1"),
    ([{"index": 2, "primary": True}, {"index": 0, "primary": False}], "r2"),
    ([], "none"),
])
def test_the_multi_rule_old_main_is_the_rule_the_live_path_puts_first(picks, old) -> None:
    assert _multi_compare(picks).old == old


async def test_the_old_main_matches_the_live_sort(monkeypatch, tenant) -> None:
    """Tie the comparison to `_match_email_to_rules_multi` itself: the rule
    the live path puts first is the one the log names as `old`."""
    _modes(monkeypatch, "email.rule_match=shadow", ORG)
    _fake(monkeypatch, p=0.9, choices={"best": "r0"})
    rules = [{**r, "enabled": True} for r in _cleanup(3)]
    _llm(monkeypatch, eng, {"matches": [
        {"index": 2, "reason": "x", "primary": False},
        {"index": 0, "reason": "y", "primary": False}]})
    monkeypatch.setattr(eng, "_load_rules", AsyncMock(return_value=rules))
    monkeypatch.setattr(eng, "_load_rule_patterns", AsyncMock(return_value={}))
    monkeypatch.setattr(eng, "_is_reply_candidate", AsyncMock(return_value=(True, "")))
    monkeypatch.setattr(eng, "_load_rule_guidance", AsyncMock(return_value={}))
    monkeypatch.setattr(eng, "_fetch_sender_history", AsyncMock(return_value=[]))
    with structlog.testing.capture_logs() as caps:
        matches = await eng._match_email_to_rules_multi(
            AsyncMock(), ACC, EMAIL, message_id=MID)
    first = rules.index(matches[0]["rule"])
    (rec,) = _records(caps, "decide.shadow")
    assert rec["old"] == f"r{first}" == "r0"


async def test_a_reply_that_is_not_a_decision_never_raises(monkeypatch, tenant) -> None:
    """`_ask_all` never raises, as its docstring says: a broken reply logs
    `decide.shadow_failed`, and the site keeps the old answer."""
    _modes(monkeypatch, "email.rule_match=shadow", ORG)

    async def not_a_decision(state, questions, **kw):
        return {"answers": "not a mapping"}

    monkeypatch.setattr(decide_mod, "decide", not_a_decision)
    with structlog.testing.capture_logs() as caps:
        out = await _rule(monkeypatch)
    assert out == {"index": 0, "reason": "x"}
    rec = _records(caps, "decide.shadow_failed")
    assert len(rec) == 1 and rec[0]["message_id"] == MID
    assert _records(caps, "decide.shadow") == []


async def test_a_facade_that_is_not_async_never_raises(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.cold_check=shadow", ORG)
    monkeypatch.setattr(decide_mod, "decide", lambda state, questions, **kw: None)
    with structlog.testing.capture_logs() as caps:
        out = await _cold(monkeypatch)
    assert out == (True, "r")
    assert _records(caps, "decide.shadow_failed")


def test_clip_fact_bounds_the_escaped_form() -> None:
    fact = df.clip_fact
    assert fact(None, 10) == "" and fact(123, 10) == "123"
    assert fact("a" * 50, 10) == "a" * 10
    # Ordinary text keeps its full raw length: a newline escapes to 2.
    assert fact("\n" * 50, 10) == "\n" * 10
    hostile = fact("\x01" * 5000, 1500)
    assert len(json.dumps(hostile, ensure_ascii=False)) - 2 <= 3000
    assert len(hostile) == 500


def _hostile_email() -> dict[str, str]:
    ctrl = "\x01\x02\x1f"
    return {**EMAIL, **{k: ctrl * 7000 for k in (
        "body", "about", "to", "cc", "subject", "attachments", "from_name",
        "from", "self", "self_name", "date")}}


def test_control_characters_in_every_field_pass_the_validator() -> None:
    """The verifier's case: 254 rules, and control characters in every field.
    The Console measures the JSON-escaped state, where each one takes six
    characters. Before fix round 1 this measured about 36 000 tokens."""
    ctrl = "\x01\x02\x1f"
    rules = _conversation() + [
        {"id": f"c{i}", "name": ctrl * 300, "instructions": ctrl * 3000,
         "system_type": None, "actions": [{"type": "LABEL"}]} for i in range(250)]
    guidance = {"": [ctrl * 400] * 50}
    history = [{"rule": ctrl * 900, "count": 9}] * 5
    requests = eng._rule_match_requests(_hostile_email(), rules, guidance, history)
    assert "best" in requests[0][1]
    for state, questions in requests:
        assert _refusal(state, questions) is None

    # The thread goes through `_thread_message`, as `build_thread_context`
    # builds it in production.
    row = SimpleNamespace(
        id="m1", from_address={"name": ctrl * 5000, "email": "x@other.com"},
        to_addresses=[{"name": ctrl * 5000, "email": "me@acme.com"}],
        cc_addresses=[{"name": ctrl * 5000, "email": "c@other.com"}],
        subject=ctrl * 5000, body_text=ctrl * 5000, snippet="", folder="inbox",
        received_at=None)
    thread = [rz._thread_message(row, "me@acme.com", frozenset(), ctrl * 5000)] * 30
    others = [
        snd._cold_question(_hostile_email()),
        lrn._sender_pin_question(ctrl * 900 + "@gmail.com",
                                 {"name": ctrl * 900, "instructions": ctrl * 9000},
                                 _pin_rows(10, ctrl * 900, ctrl * 900)),
        rz._status_question(thread, ctrl * 900, ctrl * 9000, user_sent_last=False),
    ]
    for state, questions in others:
        assert _refusal(state, questions) is None


def _escaped(state: Any) -> int:
    return len(json.dumps(state, ensure_ascii=False))


def test_each_state_keeps_its_escaped_size_within_twice_its_clips() -> None:
    """A per-field fence. The window test above sees only the total, so one
    field that goes back to a raw clip would hide inside the margin. Each
    bound is two times the sum of the raw clips of the state, plus the JSON
    keys."""
    ctrl = "\x01\x02\x1f"
    history = [{"rule": ctrl * 900, "count": 9}] * 5
    rule_state = eng._rule_state(_hostile_email(), history)
    # 2 x (from 320 + 320, to 2000, cc 2000, date 64, subject 500,
    # attachments 1000, body 1500, owner 320 + 320, about 1200, 5 x 200).
    assert _escaped(rule_state) <= 2 * 10_544 + 600
    assert _escaped(snd._cold_question(_hostile_email())[0]) <= 2 * 7_704 + 400
    row = SimpleNamespace(
        id="m1", from_address={"name": ctrl * 5000, "email": "x@other.com"},
        to_addresses=[{"name": ctrl * 5000, "email": "me@acme.com"}],
        cc_addresses=[{"name": ctrl * 5000, "email": "c@other.com"}],
        subject=ctrl * 5000, body_text=ctrl * 5000, snippet="", folder="inbox",
        received_at=None)
    message = rz._thread_message(row, "me@acme.com", frozenset(), ctrl * 5000)
    # 2 x (from 320, to 1000, cc 1000, subject 500, attachments 1000, body 1500).
    assert _escaped(message) <= 2 * 5_320 + 300
    pin_state = lrn._sender_pin_question(
        "news@gmail.com", {"name": "N", "instructions": "x"},
        _pin_rows(10, ctrl * 900, ctrl * 900))[0]
    assert _escaped(pin_state) <= 2 * (320 + 255 + 10 * (120 + 160)) + 600


def test_the_rule_log_carries_our_keys_never_a_raw_vendor_choice() -> None:
    rules = _conversation() + _cleanup(2)
    weird = eng._read_rule_match(
        _decision({"r4": 0.9, "r5": 0.1}, {"conv": "r4", "best": "R0 <script>"}), rules)
    assert weird.fields["conv"] == "unknown"  # r4 is not a conversation rule
    assert weird.fields["best"] == "unknown"
    assert weird.matched == (4,)
    padded = eng._read_rule_match(
        _decision({"r4": 0.1, "r5": 0.1}, {"conv": "r01", "best": "r1"}), rules)
    assert padded.fields["conv"] == "unknown" and padded.matched == ()
    assert padded.fields["best"] == "r1"
    plain = eng._read_rule_match(
        _decision({"r4": 0.1, "r5": 0.1}, {"conv": "none", "best": "none"}), rules)
    assert (plain.fields["conv"], plain.fields["best"], plain.fields["main"]) == (
        "none", "none", "none")


async def test_the_status_log_carries_our_keys_never_a_raw_vendor_choice(
    monkeypatch, tenant
) -> None:
    _modes(monkeypatch, "email.thread_status=shadow", ORG)
    _fake(monkeypatch, choices={"status": "maybe, said the vendor"})
    with structlog.testing.capture_logs() as caps:
        await _status(monkeypatch)
    (rec,) = _records(caps, "decide.shadow")
    assert rec["new"] == "unknown" and rec["agree"] is False


def test_one_set_of_moving_actions() -> None:
    """The rule match and the undo read ONE set (`engine._MOVE_ACTIONS`)."""
    from gateway.routes.email.automation import runner as run_mod

    assert run_mod._MOVE_ACTIONS is eng._MOVE_ACTIONS
    src = (AUTOMATION / "runner.py").read_text(encoding="utf-8")
    assert '"ARCHIVE", "MOVE_FOLDER", "TRASH", "MARK_SPAM"' not in src


# ── A structural fence: each caller names the message ──────────────────────

#: (file, called function) pairs where every call must pass `message_id=`.
_MESSAGE_ID_CALLS = (
    ("runner.py", "_match_email_to_rule"),
    ("runner.py", "_match_email_to_rules_multi"),
    ("learning.py", "_ai_confirms_sender_pattern"),
    ("engine.py", "_match_email_to_rule"),
    ("engine.py", "_match_email_to_rules_multi"),
    ("engine.py", "_llm_pick_rule"),
    ("engine.py", "_llm_pick_rules"),
    ("replyzero.py", "_llm_determine_thread_status"),
    ("senders.py", "_llm_is_cold"),
)


def _calls_without_message_id(source: str, name: str) -> list[int]:
    """The line of each call to ``name`` that passes no ``message_id=``."""
    missing: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = func.id if isinstance(func, ast.Name) else (
            func.attr if isinstance(func, ast.Attribute) else None)
        if called == name and not any(k.arg == "message_id" for k in node.keywords):
            missing.append(node.lineno)
    return missing


@pytest.mark.parametrize(("filename", "name"), _MESSAGE_ID_CALLS)
def test_every_decision_call_names_its_message(filename, name) -> None:
    source = (AUTOMATION / filename).read_text(encoding="utf-8")
    assert f"{name}(" in source, (filename, name)
    assert _calls_without_message_id(source, name) == [], (filename, name)


def test_the_message_id_fence_can_fail() -> None:
    source = (
        "async def f(db, aid, email):\n"
        "    await _match_email_to_rule(db, aid, email)\n"
        "    await _match_email_to_rule(db, aid, email, message_id='m')\n"
    )
    assert _calls_without_message_id(source, "_match_email_to_rule") == [2]


# ── APR-2: the approval mark rides in the ONE status request (§26) ─────────
#
# Spec: ``email_app_master_plan.md`` §26.2, §26.3 and §26.7 items 1, 2 and 4.
# The flag is ``EMAIL_APPROVAL_ASK_ORGS``. Off, the request, the state, the
# guidance and the writer statement are those of before, byte for byte.
# These tests fake the TRANSPORT (``console_resolve.decide_on_console``), so
# the real ``acb_llm.decide`` and its parse ``_decision`` run. A missing or
# unreadable ``approval`` answer then voids the whole decision (§26.2 item 7).
# Mutations these catch (R7): the question asked with the flag off, the mark
# asked in `shadow`, a mark asked when the owner's side sent last, a partial
# decision that writes a status, and the column written with the flag off.

from gateway.routes.email.automation import approval_ask as apr  # noqa: E402

OWNER_NAME = "Meera Iyer"

#: A readable answer of each question, as the Console door sends it.
STATUS_REPLY = {"type": "choice", "choice": "REPLY",
                "probabilities": {"REPLY": 0.9}, "confidence": 0.9}


def _approval_flag(monkeypatch, value: str) -> None:
    monkeypatch.setenv("EMAIL_APPROVAL_ASK_ORGS", value)
    _clear_caches()


class _Transport:
    """A fake ``console_resolve.decide_on_console``. It records each wire
    payload and answers 200 with ``answers``."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.payloads: list[dict[str, Any]] = []

    async def __call__(self, payload, **kwargs):
        self.payloads.append(payload)
        return 200, {"answers": self.answers, "request_id": "req-apr"}


def _transport(monkeypatch, answers: dict[str, Any]) -> _Transport:
    from acb_auth import console_resolve

    monkeypatch.setenv("DECIDE_ENABLED", "true")
    _clear_caches()
    fake = _Transport(answers)
    monkeypatch.setattr(console_resolve, "decide_on_console", fake)
    return fake


async def _status_on(monkeypatch, *, flag: str, answers: dict[str, Any]) -> tuple[Any, _Transport]:
    """The `on` status ask of the read step, as `_determine_status_of` runs
    it: `read_ask` decides the mark, and `carry` passes it on."""
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, flag)
    fake = _transport(monkeypatch, answers)
    db = AsyncMock()
    db.execute.return_value = MagicMock(scalar=MagicMock(return_value=OWNER_NAME))
    ask = await apr.read_ask(db, ACC)
    verdict = await rz._llm_determine_thread_status(
        "thread", SECRET_OWNER, SECRET_ABOUT, user_sent_last=False,
        account_id=ACC, thread_messages=THREAD, message_id=MID,
        **apr.carry(ask))
    return verdict, fake


async def test_flag_on_one_request_holds_status_and_approval(monkeypatch, tenant) -> None:
    """§26.7 item 1: one request, two questions, the clause and the name.
    Both answers parse, and the verdict holds the status and the mark."""
    verdict, fake = await _status_on(monkeypatch, flag=ORG, answers={
        "status": STATUS_REPLY, "approval": {"type": "boolean", "probability": 0.8}})
    (payload,) = fake.payloads
    assert set(payload["questions"]) == {"status", "approval"}
    assert payload["questions"]["approval"]["type"] == "boolean"
    assert rz._APPROVAL_STATUS_CLAUSE in payload["questions"]["status"]["instructions"]
    assert payload["state"]["mailbox_owner"]["name"] == OWNER_NAME
    assert verdict == ("REPLY", True) and verdict.approval is True


@pytest.mark.parametrize("approval", [
    None, {"type": "boolean"}, {"type": "boolean", "probability": "high"},
    {"type": "choice", "choice": "yes"}])
async def test_a_missing_or_unreadable_mark_voids_the_decision(
    monkeypatch, tenant, approval,
) -> None:
    """§26.2 item 7 (amended): the real parse refuses a missing `approval`,
    or a boolean with no probability. The whole ask is then no decision, so
    the status is not written either."""
    answers = {"status": STATUS_REPLY}
    if approval is not None:
        answers["approval"] = approval
    with structlog.testing.capture_logs() as caps, \
            pytest.raises(eng.DecisionUnavailable):
        await _status_on(monkeypatch, flag=ORG, answers=answers)
    (rec,) = _records(caps, "decide.unavailable")
    assert rec["decide_reason"].startswith("unreadable answer"), rec


@pytest.mark.parametrize("flag", ["", "22222222-2222-2222-2222-222222222222"])
async def test_flag_off_keeps_the_request_of_before(monkeypatch, tenant, flag) -> None:
    """§26.7 item 2: with the flag off (empty, or another org), the request,
    the state keys and the guidance are the old ones, byte for byte. A reply
    with no `approval` answer is then a full decision."""
    from acb_llm.decide import _wire_questions

    verdict, fake = await _status_on(monkeypatch, flag=flag, answers={"status": STATUS_REPLY})
    (payload,) = fake.payloads
    old_state, old_questions = rz._status_question(
        THREAD, SECRET_OWNER, SECRET_ABOUT, user_sent_last=False)
    assert json.dumps(payload["state"]) == json.dumps(old_state)
    assert payload["questions"] == _wire_questions(old_questions)
    assert set(payload["questions"]) == {"status"}
    assert payload["questions"]["status"]["instructions"] == df.instructions(
        rz._STATUS_QUESTION, rz._STATUS_GUIDANCE)
    assert set(payload["state"]["mailbox_owner"]) == {"address", "about"}
    assert verdict == ("REPLY", True) and type(verdict) is tuple


async def test_shadow_asks_no_mark(monkeypatch, tenant) -> None:
    """§26.1: in `off` and `shadow` no mark exists, so `read_ask` reads
    nothing, even with the flag on."""
    db = AsyncMock()
    for modes in ("", "email.thread_status=shadow"):
        _modes(monkeypatch, modes, ORG)
        _approval_flag(monkeypatch, ORG)
        assert await apr.read_ask(db, ACC) is None
    db.execute.assert_not_awaited()


async def test_flag_off_reads_no_owner_name(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, "")
    db = AsyncMock()
    assert await apr.read_ask(db, ACC) is None
    db.execute.assert_not_awaited()
    assert apr.carry(None) == {}


async def test_a_failed_name_read_still_asks_the_mark(monkeypatch, tenant) -> None:
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, "*")
    db = AsyncMock()
    db.execute.side_effect = RuntimeError("no row")
    assert await apr.read_ask(db, ACC) == apr.ApprovalAsk(owner_name="")


def _ctx(our_side_last: bool) -> Any:
    return rz.ThreadContext(
        thread_id="t1", last_message_id="m9", last_message_at=None,
        our_side_last=our_side_last, has_external=True, thread_text="thread",
        messages=THREAD)


def _mock_reads(monkeypatch, our_side_last: bool) -> None:
    """Each read of the status path except the owner's name, which the
    ``db`` of the test answers."""
    monkeypatch.setattr(rz, "build_thread_context", AsyncMock(return_value=_ctx(our_side_last)))
    monkeypatch.setattr(rz, "_thread_is_self_only", AsyncMock(return_value=False))
    monkeypatch.setattr(rz, "_status_corrections_block", AsyncMock(return_value=""))
    monkeypatch.setattr(rz, "_load_assistant_about", AsyncMock(return_value=(SECRET_ABOUT, "")))
    monkeypatch.setattr(rz, "resolve_self", AsyncMock(return_value=SimpleNamespace(
        address=SECRET_OWNER, self_addresses=frozenset({SECRET_OWNER}))))
    monkeypatch.setattr(eng, "_decide_member", AsyncMock(return_value=None))


def _name_db() -> AsyncMock:
    db = AsyncMock()
    db.execute.return_value = MagicMock(scalar=MagicMock(return_value=OWNER_NAME))
    return db


@pytest.mark.parametrize("our_side_last", [True, False])
async def test_the_read_clears_the_mark_when_the_owners_side_sent_last(
    monkeypatch, tenant, our_side_last,
) -> None:
    """APR-2 fix round 2 (§26.2 item 8): with the flag on and the owner's
    side last, the read gives CLEAR. It reads no name, so no statement runs."""
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, ORG)
    _mock_reads(monkeypatch, our_side_last)
    db = _name_db()
    read = await rz.read_thread_status(db, ACC, "t1", trigger="inbound")
    if our_side_last:
        assert read.approval is apr.CLEAR
        db.execute.assert_not_awaited()
    else:
        assert read.approval == apr.ApprovalAsk(OWNER_NAME)


@pytest.mark.parametrize("flag", [ORG, ""])
async def test_the_job_path_clears_the_mark_when_the_owners_side_sent_last(
    monkeypatch, tenant, flag,
) -> None:
    """APR-2 fix round 2: the job path (read, ask, `_determined_matches`,
    `_projection_of`, `_write_projection`) can write NEEDS_REPLY when the
    owner's side sent last. With the flag on, the request holds only
    `status`, and the plan carries the mark None, so the writer writes NULL.
    With the flag off, the plan carries no mark at all."""
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, flag)
    _mock_reads(monkeypatch, True)
    fake = _transport(monkeypatch, {"status": {
        "type": "choice", "choice": "REPLY", "probabilities": {"REPLY": 0.9}, "confidence": 0.9}})
    read = await rz.read_thread_status(_name_db(), ACC, "t1", trigger="inbound")
    verdict = await rz.ask_thread_status(read)
    (payload,) = fake.payloads
    assert set(payload["questions"]) == {"status"}
    assert "name" not in payload["state"]["mailbox_owner"]
    monkeypatch.setattr(rz, "_restore_conversation_messages", AsyncMock())
    matches = await rz._determined_matches(
        AsyncMock(), None, ACC, "t1", verdict[0], _TARGET, [], **apr.carry(verdict))
    row = SimpleNamespace(thread_id="t1", id="m1", received_at=None)
    plan = await rz._projection_of(AsyncMock(), ACC, row, matches)
    upsert = AsyncMock()
    monkeypatch.setattr(rz, "_upsert_thread_status", upsert)
    await rz._write_projection(AsyncMock(), ACC, row, plan)
    assert plan[0] == "NEEDS_REPLY"
    if flag:
        assert verdict == ("REPLY", True) and verdict.approval is None
        assert plan[3] == {"approval": None}
        assert upsert.await_args.kwargs["approval"] is None
    else:
        assert type(verdict) is tuple and plan[3] == {}
        assert "approval" not in upsert.await_args.kwargs


async def test_the_resolver_ask_clears_the_mark_too(monkeypatch, tenant) -> None:
    """`_determine_status_of` applies the same rule as `read_thread_status`,
    so the two paths that ask the status agree (APR-2 fix round 2)."""
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, ORG)
    _mock_reads(monkeypatch, True)
    fake = _transport(monkeypatch, {"status": {
        "type": "choice", "choice": "REPLY", "probabilities": {"REPLY": 0.9}, "confidence": 0.9}})
    db = _name_db()
    verdict = await rz._determine_status_of(
        db, ACC, SimpleNamespace(thread_id="t1", id="m1"))
    (payload,) = fake.payloads
    assert set(payload["questions"]) == {"status"}
    assert verdict == ("REPLY", True) and verdict.approval is None
    db.execute.assert_not_awaited()


GOLDEN = Path(__file__).parent / "golden" / "email_status_ask_flag_off.json"


@pytest.mark.parametrize("case", sorted(json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"]))
@pytest.mark.parametrize("flag", ["", ORG])
async def test_the_request_with_no_mark_is_the_golden_of_main(
    monkeypatch, tenant, case, flag,
) -> None:
    """§26.7 item 2: the golden holds the wire payload of origin/main before
    APR-2. With the flag off, the request is those bytes. With the flag on
    and CLEAR (the owner's side sent last), it is the same bytes. To write
    the golden again, run the old ``_status_question`` of main over each
    ``input``. Do that only when a change of the request is a decision."""
    gold = json.loads(GOLDEN.read_text(encoding="utf-8"))["cases"][case]
    _modes(monkeypatch, "email.thread_status=on", ORG)
    _approval_flag(monkeypatch, flag)
    fake = _transport(monkeypatch, {"status": {
        "type": "choice", "choice": "AWAITING_REPLY",
        "probabilities": {"AWAITING_REPLY": 0.9}, "confidence": 0.9}})
    given = gold["input"]
    await rz._llm_determine_thread_status(
        "thread", given["user_email"], given["about"],
        user_sent_last=given["user_sent_last"], corrections=given["corrections"],
        account_id=ACC, thread_messages=given["messages"], message_id=MID,
        **apr.carry(apr.CLEAR if flag else None))
    (payload,) = fake.payloads
    for key in ("state", "questions"):
        assert json.dumps(payload[key], ensure_ascii=False) == json.dumps(
            gold[key], ensure_ascii=False), key


@pytest.mark.parametrize(("p", "mark"), [
    (0.7, True), (0.95, True), (0.69, False), (0.0, False),
    (float("nan"), None), (1.5, None), (-0.1, None)])
def test_the_mark_reads_at_0_7(p, mark) -> None:
    """§26.2 item 6: true at 0.7 or more, false under it. After the parse,
    only a probability out of 0 to 1 (or NaN) reads as no mark."""
    decision = _decision({"approval": p}, {"status": "REPLY"})
    verdict, fields = rz._read_status(
        decision, False, approval=apr.ApprovalAsk(OWNER_NAME))
    assert verdict == ("REPLY", True)
    assert verdict.approval is mark
    assert fields["approval"] is mark


def test_a_decision_with_no_mark_is_no_decision() -> None:
    """A `Decision` that holds no `approval` raises in the read, so
    `decide_features.ask` gives no decision, as the parse does."""
    with pytest.raises(KeyError):
        rz._read_status(_decision({}, {"status": "REPLY"}), False,
                        approval=apr.ApprovalAsk())


def test_the_read_with_no_mark_is_the_old_tuple() -> None:
    verdict, fields = rz._read_status(_decision({"approval": 0.9}, {"status": "REPLY"}), False)
    assert type(verdict) is tuple and "approval" not in fields


def test_the_approval_question_names_no_option_key_and_passes_the_validator() -> None:
    for user_sent_last in (True, False):
        state, questions = rz._status_question(
            [{**THREAD[1], "body": "b" * 1_500}] * 50, SECRET_OWNER, "a" * 5_000,
            user_sent_last=user_sent_last, approval=apr.ApprovalAsk("N" * 1_000))
        assert _refusal(state, questions) is None
        assert len(state["mailbox_owner"]["name"]) <= apr.NAME_CLIP
        for question in questions.values():
            first, second = question.instructions.split("\n")[:2]
            assert first.endswith("?") and second == "Guidance:"
            for key in KEYS:
                assert key not in question.instructions, (key, question.instructions)


def test_carry_passes_the_mark_only_when_asked() -> None:
    assert apr.carry(("REPLY", True)) == {}
    assert apr.carry(apr.Verdict("REPLY", True, None)) == {"approval": None}
    assert apr.carry(apr.Verdict("REPLY", True, False)) == {"approval": False}
    assert apr.carry(apr.ApprovalAsk("x")) == {"approval": apr.ApprovalAsk("x")}
    status, reaches_bar = apr.Verdict("DONE", False, True)
    assert (status, reaches_bar) == ("DONE", False)


class _RecordingDb:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, statement, params=None):
        self.calls.append((str(statement), dict(params or {})))
        return MagicMock(fetchone=MagicMock(return_value=(1,)))


async def _upsert(monkeypatch, flag: str, **kw) -> list[tuple[str, dict[str, Any]]]:
    _approval_flag(monkeypatch, flag)
    db = _RecordingDb()
    await rz._upsert_thread_status(
        db, ACC, "t1", "NEEDS_REPLY", "m1", None, "r", guard=True, seen_at=None, **kw)
    await rz._upsert_thread_status(db, ACC, "t1", "FYI", "m1", None, "r", **kw)
    return db.calls


async def test_the_writer_statement_is_the_old_one_with_the_flag_off(monkeypatch, tenant) -> None:
    """§26.3 item 2 (fix round 4): with no mark, the statement and its
    parameters are the old ones, with the flag on or off. The writer reads
    no flag. Only `approval_ask.write_mark` gives a mark, and with the flag
    off it gives none, so no flag-off write names the column."""
    old = await _upsert(monkeypatch, "")
    assert all("approval_ask" not in sql and "appr" not in p for sql, p in old)
    assert await _upsert(monkeypatch, ORG) == old
    _approval_flag(monkeypatch, "")
    for mark in ({}, {"approval": True}, {"approval": None}):
        assert apr.write_mark(mark) == {}
    assert await _upsert(monkeypatch, "", **apr.write_mark({"approval": True})) == old


async def test_an_automated_write_keeps_the_mark_of_a_held_row(monkeypatch, tenant) -> None:
    """Fix round 4 (task 3995 with APR-2): with Mark done on, an automated
    write keeps the stored mark of a held row, with the one held CASE of
    `mark_done.keep_held_expression`. A write of the member sets the mark."""
    from gateway.routes.email.automation import mark_done

    monkeypatch.setattr(mark_done, "mark_done_on", lambda *a, **k: True)
    automated, member = await _upsert(monkeypatch, ORG, approval=True)
    held = mark_done.held_sql("email_thread_status")
    assert (f"approval_ask = CASE WHEN {held} THEN email_thread_status.approval_ask "
            "ELSE EXCLUDED.approval_ask END,") in automated[0]
    assert "approval_ask = EXCLUDED.approval_ask," in member[0]


def test_a_verdict_survives_copy_and_pickle() -> None:
    import copy
    import pickle

    verdict = apr.Verdict("REPLY", True, False)
    for twin in (copy.copy(verdict), copy.deepcopy(verdict),
                 pickle.loads(pickle.dumps(verdict))):
        assert type(twin) is apr.Verdict
        assert twin == ("REPLY", True) and twin.approval is False


async def test_the_writer_names_the_column_with_the_flag_on(monkeypatch, tenant) -> None:
    for mark in (True, False, None):
        calls = await _upsert(monkeypatch, ORG, approval=mark)
        for sql, params in calls:
            assert "reason, classified_at, approval_ask)" in sql
            assert "approval_ask = EXCLUDED.approval_ask" in sql
            assert params["appr"] is mark


_TARGET = {"id": "r1", "name": "Needs Reply", "system_type": "REPLY"}


async def test_the_determined_match_carries_the_mark_to_the_projection(
    monkeypatch, tenant,
) -> None:
    """§26.3 item 3: `_determined_matches`, `_projection_of` and
    `_write_projection` take the mark to the writer (flag on)."""
    _approval_flag(monkeypatch, ORG)
    monkeypatch.setattr(rz, "_restore_conversation_messages", AsyncMock())
    monkeypatch.setattr(rz, "_thread_is_self_only", AsyncMock(return_value=False))
    plain = await rz._determined_matches(AsyncMock(), None, ACC, "t1", "REPLY", _TARGET, [])
    assert apr.MATCH_KEY not in plain[0]
    marked = await rz._determined_matches(
        AsyncMock(), None, ACC, "t1", "REPLY", _TARGET, [], approval=True)
    row = SimpleNamespace(thread_id="t1", id="m1", received_at=None)
    plan = await rz._projection_of(AsyncMock(), ACC, row, marked)
    assert plan == ("NEEDS_REPLY", "Thread status: REPLY", "Needs Reply", {"approval": True})
    upsert = AsyncMock()
    monkeypatch.setattr(rz, "_upsert_thread_status", upsert)
    await rz._write_projection(AsyncMock(), ACC, row, plan)
    assert upsert.await_args.kwargs["approval"] is True
    await rz._write_projection(AsyncMock(), ACC, row, (*plan[:3], {}))
    assert "approval" not in upsert.await_args.kwargs


#: A plain rule match of the per-message pick: no decided status, no mark.
_RULE_MATCH = {"rule": {"system_type": "REPLY", "name": "Needs Reply"}, "reason": "rule match"}


@pytest.mark.parametrize(("flag", "mark"), [(ORG, {"approval": None}), ("", {})])
async def test_a_plain_rule_match_projects_the_mark_none(monkeypatch, tenant, flag, mark) -> None:
    """APR-2 fix round 3 (§26.3 item 6): with the flag on, a projection of
    a plain rule match (the fallback of `_resolve_on` too) writes the mark
    None, so an old TRUE does not stay on NEEDS_REPLY. Off, no mark."""
    _approval_flag(monkeypatch, flag)
    monkeypatch.setattr(rz, "_thread_is_self_only", AsyncMock(return_value=False))
    row = SimpleNamespace(thread_id="t1", id="m1", received_at=None)
    plan = await rz._projection_of(AsyncMock(), ACC, row, [_RULE_MATCH])
    assert plan == ("NEEDS_REPLY", "rule match", "Needs Reply", mark)
    # A determined match with no mark (a plain verdict) projects the same.
    monkeypatch.setattr(rz, "_restore_conversation_messages", AsyncMock())
    plain = await rz._determined_matches(AsyncMock(), None, ACC, "t1", "REPLY", _TARGET, [])
    assert (await rz._projection_of(AsyncMock(), ACC, row, plain))[3] == mark


@pytest.mark.parametrize(("flag", "mark"), [(ORG, {"approval": None}), ("", {})])
async def test_a_self_only_thread_drops_the_mark_of_its_match(
    monkeypatch, tenant, flag, mark,
) -> None:
    """D-EM-27 with APR-2: a self-only thread projects FYI, and the mark of
    the determined match does not reach the writer."""
    _approval_flag(monkeypatch, flag)
    monkeypatch.setattr(rz, "_restore_conversation_messages", AsyncMock())
    monkeypatch.setattr(rz, "_thread_is_self_only", AsyncMock(return_value=True))
    marked = await rz._determined_matches(
        AsyncMock(), None, ACC, "t1", "REPLY", _TARGET, [], approval=True)
    row = SimpleNamespace(thread_id="t1", id="m1", received_at=None)
    plan = await rz._projection_of(AsyncMock(), ACC, row, marked)
    assert plan == ("FYI", rz.SELF_ONLY_REASON, "FYI", mark)


@pytest.mark.parametrize("flag", [ORG, ""])
async def test_write_thread_status_takes_the_mark_of_a_verdict(monkeypatch, tenant, flag) -> None:
    """With the flag on, a plain verdict writes the mark None and a Verdict
    writes its mark. With the flag off, the call is the old one."""
    _approval_flag(monkeypatch, flag)
    upsert = AsyncMock(return_value=True)
    monkeypatch.setattr(rz, "_upsert_thread_status", upsert)
    ctx = rz.ThreadContext(
        thread_id="t1", last_message_id="m9", last_message_at=None,
        our_side_last=False, has_external=True, thread_text="thread", messages=THREAD)
    read = rz.StatusRead(account_id=ACC, thread_id="t1", trigger="inbound", ctx=ctx,
                         acc_email=SECRET_OWNER, about="", model="m", self_only=False)
    assert await rz.write_thread_status(AsyncMock(), read, ("REPLY", True)) == (
        "NEEDS_REPLY", "Needs Reply")
    if flag:
        assert upsert.await_args.kwargs["approval"] is None
        await rz.write_thread_status(AsyncMock(), read, apr.Verdict("REPLY", True, False))
        assert upsert.await_args.kwargs["approval"] is False
    else:
        assert "approval" not in upsert.await_args.kwargs
    self_only = rz.StatusRead(account_id=ACC, thread_id="t1", trigger="inbound", ctx=ctx,
                              acc_email=SECRET_OWNER, about="", model="m", self_only=True)
    await rz.write_thread_status(AsyncMock(), self_only, None)
    assert upsert.await_args.args[3] == "FYI"
    assert upsert.await_args.kwargs.get("approval", "absent") == (None if flag else "absent")


# ── APR-6 (task 6430, §26.2 item 8): a colleague sent last ─────────────────
#
# These tests start from the STORED ROWS of a thread, so the real
# ``build_thread_context``, ``read_ask``, ``_status_question`` and parse run.
# The golden section ``from_rows`` holds what the code of main (b9615bfc78,
# before APR-6) sent for the same rows. Mutations these catch (R7): a
# colleague ask that asks no mark, a mark asked when the OWNER sent last,
# recipients that the flag off, `shadow` or another newest sender carries, a
# colleague clause in a request of the other party, and two readers that
# disagree.

FROM_ROWS = json.loads(GOLDEN.read_text(encoding="utf-8"))["from_rows"]
OWNER_LAST = ("owner_last_sent", "owner_last_second_mailbox", "owner_reply_pending")
MARK_09 = {"type": "boolean", "probability": 0.9}


def _row_db(given: dict[str, Any]) -> AsyncMock:
    """The thread rows, the extra domains of the organisation, the mailbox and
    the name of the owner. Each other read of the status path is a fake of
    :func:`_rows_env`."""
    from datetime import datetime

    stored = [SimpleNamespace(**{**r, "received_at": datetime.fromisoformat(r["received_at"])})
              for r in given["rows"]]
    box = SimpleNamespace(email_address=given["user_email"], provider="microsoft",
                          credentials_encrypted="x")
    domains = SimpleNamespace(org_domains=given.get("org_domains"))

    async def execute(statement, params=None):
        sql = str(statement)
        if "FROM email_messages" in sql:
            return MagicMock(fetchall=MagicMock(return_value=stored))
        if "SELECT org_domains" in sql:
            return MagicMock(fetchone=MagicMock(return_value=domains))
        if "SELECT email_address, provider" in sql:
            return MagicMock(fetchone=MagicMock(return_value=box))
        assert sql == apr._OWNER_NAME_SQL
        return MagicMock(scalar=MagicMock(return_value=OWNER_NAME))

    db = AsyncMock()
    db.execute.side_effect = execute
    return db


def _rows_env(monkeypatch, given: dict[str, Any], *, flag: str, mode: str = "on",
              status: str = "REPLY") -> _Transport:
    _modes(monkeypatch, f"email.thread_status={mode}", ORG)
    _approval_flag(monkeypatch, flag)
    own = frozenset(given["self_addresses"])
    for name, value in {
        "_attachment_summaries": {}, "_thread_is_self_only": False,
        "_status_corrections_block": "", "resolve_self_addresses": own,
        "_load_assistant_about": (given["about"], ""),
        "resolve_self": SimpleNamespace(address=given["user_email"], self_addresses=own),
    }.items():
        monkeypatch.setattr(rz, name, AsyncMock(return_value=value))
    monkeypatch.setattr(eng, "_decide_member", AsyncMock(return_value=None))
    return _transport(monkeypatch, {
        "status": {**STATUS_REPLY, "choice": status, "probabilities": {status: 0.9}},
        "approval": MARK_09})


async def _read_rows(given: dict[str, Any]) -> Any:
    """The read step, as ``read_job_status`` and ``_mark_thread_replied`` run it."""
    pending = given["pending_reply"]
    return await rz.read_thread_status(
        _row_db(given), ACC, "t1", trigger="inbound", about=given["about"],
        acc_email=given["user_email"], self_addresses=frozenset(given["self_addresses"]),
        pending_reply=tuple(pending) if pending else None)


async def _ask_rows(monkeypatch, given: dict[str, Any], *, flag: str) -> tuple[Any, Any, dict]:
    fake = _rows_env(monkeypatch, given, flag=flag)
    read = await _read_rows(given)
    verdict = await rz.ask_thread_status(read)
    (payload,) = fake.payloads
    return read, verdict, {k: payload[k] for k in ("state", "questions")}


def _bytes(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


@pytest.mark.parametrize("case", sorted(FROM_ROWS))
async def test_flag_off_each_thread_sends_the_request_of_main(monkeypatch, tenant, case) -> None:
    """§26.7 APR-6 item 1, for a colleague and for each other newest sender."""
    gold = FROM_ROWS[case]
    read, verdict, sent = await _ask_rows(monkeypatch, gold["input"], flag="")
    assert _bytes(sent) == _bytes(gold["off"])
    assert read.approval is None and type(verdict) is tuple


@pytest.mark.parametrize("case", OWNER_LAST)
async def test_flag_on_and_the_owner_last_asks_no_mark(monkeypatch, tenant, case) -> None:
    """§26.7 APR-6 item 3: the Sent folder, a second mailbox of the owner,
    and a reply that waits for its sync. Each has a colleague ask before it."""
    gold = FROM_ROWS[case]
    read, verdict, sent = await _ask_rows(monkeypatch, gold["input"], flag=ORG)
    assert _bytes(sent) == _bytes(gold["off"])
    assert read.ctx.our_side_last is True and read.ctx.colleague_last is False
    assert read.approval is apr.CLEAR and verdict.approval is None


async def test_flag_on_and_the_other_party_last_keeps_the_request_of_apr2(
    monkeypatch, tenant,
) -> None:
    """§26.7 APR-6 item 4: with a colleague mail in the middle, the request
    holds the APR-2 bytes. No colleague recipient and no colleague clause."""
    gold = FROM_ROWS["other_party_last"]
    read, verdict, sent = await _ask_rows(monkeypatch, gold["input"], flag=ORG)
    assert _bytes(sent) == _bytes(gold["on"])
    assert read.ctx.colleague_last is False and verdict.approval is True


async def test_flag_on_and_a_colleague_last_asks_the_mark(monkeypatch, tenant) -> None:
    """§26.7 APR-6 item 2: one request, both questions, the recipients of
    the newest message only, and the colleague clauses."""
    gold = FROM_ROWS["colleague_last"]
    read, verdict, sent = await _ask_rows(monkeypatch, gold["input"], flag=ORG)
    assert read.ctx.our_side_last is True and read.ctx.colleague_last is True
    assert set(sent["questions"]) == {"status", "approval"}
    assert verdict == ("REPLY", True) and verdict.approval is True
    assert sent["state"]["mailbox_owner"]["name"] == OWNER_NAME
    assert sent["state"]["last_message_side"] == "owner_organisation"
    # Our side sent last, so FYI stays out of the options, as on main.
    assert sent["questions"]["status"]["criteria"] == (
        gold["off"]["questions"]["status"]["criteria"])
    facts = [(m["side"], m["to"], m["cc"], m["owner_cc_only"]) for m in sent["state"]["thread"]]
    assert facts == [
        ("other_party", "rohit@example.in", "owner@example.in", True),
        ("owner_organisation", "", "", False),
        ("owner", "", "", False),
        ("owner_organisation", "Meera Iyer <owner@example.in>", "accounts@example.in", False)]
    # Only the recipients of the newest message differ from main.
    *older, newest = sent["state"]["thread"]
    blank = [*older, {**newest, "to": "", "cc": "", "owner_cc_only": False}]
    assert _bytes(blank) == _bytes(gold["off"]["state"]["thread"])
    status = sent["questions"]["status"]["instructions"]
    assert status == "\n".join((gold["off"]["questions"]["status"]["instructions"],
                                rz._APPROVAL_STATUS_CLAUSE, rz._COLLEAGUE_STATUS_CLAUSE))
    mark = sent["questions"]["approval"]["instructions"]
    assert "- Weigh the newest message that the owner did not send." in mark
    assert "- An ask to another person, with the owner on Cc, is not an ask to the owner." in mark
    assert "is not from the owner's side" not in mark


def _long_thread(*, body: int, to: int, cc: int) -> dict[str, Any]:
    """A customer's question, then nine replies of a colleague. The owner is
    the last person on Cc, behind *cc* - 1 colleagues."""
    def people(n: int) -> list[dict[str, str]]:
        return [{"name": f"Colleague Name {i:02d}", "email": f"colleague.name{i:02d}@example.in"}
                for i in range(n)]

    given = json.loads(json.dumps(FROM_ROWS["colleague_last"]["input"]))
    row = given["rows"][-1]
    given["rows"] = [{
        **row, "id": f"m{i}", "to_addresses": people(to),
        "cc_addresses": [*people(cc - 1), {"name": "Meera Iyer", "email": "owner@example.in"}],
        "from_address": row["from_address"] if i else {
            "name": "Asha Verma", "email": "asha@customer.example"},
        "received_at": f"2026-12-28T{8 + i:02d}:00:00+00:00",
        "body_text": f"Message {i}. ".ljust(body, "x"),
    } for i in range(10)]
    return given


@pytest.mark.parametrize(("body", "to", "cc", "main"), [
    (300, 1, 15, 10), (300, 1, 25, 10), (300, 25, 25, 10), (480, 1, 25, 10),
    (560, 1, 3, 10), (600, 1, 25, 9), (1000, 25, 25, 6), (1500, 25, 25, 4),
])
async def test_a_long_cc_list_costs_no_older_message(
    monkeypatch, tenant, body, to, cc, main,
) -> None:
    """§26.7 APR-6 item 12. Only the newest message holds the recipients, and
    they do not count in the fixed budget of the thread. So the request keeps
    exactly the messages of main, with the customer's question where main
    keeps it. In the rows of 480 and 560, main is almost at the budget. With the flag off, the request IS the one of main."""
    given = _long_thread(body=body, to=to, cc=cc)
    _read, _verdict, off = await _ask_rows(monkeypatch, given, flag="")
    read, _verdict, on = await _ask_rows(monkeypatch, given, flag=ORG)
    before, thread = off["state"]["thread"], on["state"]["thread"]
    assert (len(before), len(thread)) == (main, main)
    held = [m["side"] for m in before].count("other_party")
    assert [m["side"] for m in thread].count("other_party") == held == (main == 10)
    assert on["state"]["earlier_messages_omitted"] == 10 - main

    *older, newest = thread
    assert older == before[:-1]
    assert not [m for m in older if m["side"] == "owner_organisation"
                and (m["to"] or m["cc"] or m["owner_cc_only"])]
    # Each list has the clip of every other message. The flag reads the full lists.
    assert newest["to"].startswith("Colleague Name 00 <") and len(newest["to"]) <= 1000
    assert newest["cc"].startswith("Colleague Name 00 <") and len(newest["cc"]) <= 1000
    assert newest["owner_cc_only"] is True

    # The eval builder makes the same thread from the full lists.
    build = _eval_module(monkeypatch, "build_bodies")
    full = [{**m, "to": rz._fmt_addr_list(r["to_addresses"]),
             "cc": rz._fmt_addr_list(r["cc_addresses"]), "owner_cc_only": True}
            for m, r in zip(read.ctx.messages, given["rows"], strict=True)]
    case = {"id": "long", "thread": full,
            "email": {"self": given["user_email"], "name": OWNER_NAME, "about": given["about"]}}
    assert _bytes(build.thread_status_body(case, approval=True)["state"]) == _bytes(on["state"])


@pytest.mark.parametrize("body", [None, "", "I will check it today."])
async def test_the_owners_sent_reply_never_reads_as_a_colleague(
    monkeypatch, tenant, body,
) -> None:
    """§26.7 APR-6 item 3, the real ``_mark_thread_replied``. The owner just
    sent a reply, and it is not in the store. A mail with only HTML or only
    a file has no text, so no pending reply exists. The colleague's ask is
    then the newest stored mail, and the request must still be the one of
    main: no mark, no recipient. The write holds the mark NULL."""
    given = FROM_ROWS["colleague_last"]["input"]
    fake = _rows_env(monkeypatch, given, flag=ORG)

    @asynccontextmanager
    async def session():
        yield _row_db(given)

    upsert = AsyncMock(return_value=True)
    for name, value in {"_tenant_session": session, "_upsert_thread_status": upsert,
                        "status_stamp": AsyncMock(return_value=None)}.items():
        monkeypatch.setattr(rz, name, value)
    contexts: list[Any] = []
    real = rz.build_thread_context

    async def build(*a, **kw):
        contexts.append(await real(*a, **kw))
        return contexts[-1]

    monkeypatch.setattr(rz, "build_thread_context", build)
    await rz._mark_thread_replied(ACC, "t1", body, "Re: x", labels=False)
    (payload,) = fake.payloads
    assert contexts[0].colleague_last is False
    assert set(payload["questions"]) == {"status"}
    if not body:
        assert _bytes({k: payload[k] for k in ("state", "questions")}) == _bytes(
            FROM_ROWS["colleague_last"]["off"])
    assert upsert.await_args.args[3] == "AWAITING"
    assert upsert.await_args.kwargs["approval"] is None


@pytest.mark.parametrize("domains", [["Partner-Group.example"], None])
async def test_a_colleague_on_an_extra_domain_asks_the_mark(monkeypatch, tenant, domains) -> None:
    """A colleague can write from another domain of the organisation
    (``email_assistant_settings.org_domains``, read by the real
    ``resolve_org_domains``). The control is the same mail with no such
    domain: its sender is the other party."""
    given = json.loads(json.dumps(FROM_ROWS["colleague_last"]["input"]))
    given["org_domains"] = domains
    given["rows"][-1]["from_address"]["email"] = "rohit@partner-group.example"
    read, verdict, sent = await _ask_rows(monkeypatch, given, flag=ORG)
    newest = sent["state"]["thread"][-1]
    assert set(sent["questions"]) == {"status", "approval"} and verdict.approval is True
    assert newest["cc"] == "accounts@example.in"
    assert read.ctx.colleague_last is bool(domains)
    assert newest["side"] == ("owner_organisation" if domains else "other_party")
    clause = rz._COLLEAGUE_STATUS_CLAUSE in sent["questions"]["status"]["instructions"]
    assert clause is bool(domains)


@pytest.mark.parametrize(("mode", "flag"), [("shadow", ORG), ("on", ""), ("on", ACC)])
async def test_colleague_recipients_need_the_flag_and_mode_on(
    monkeypatch, tenant, mode, flag,
) -> None:
    """The recipients of a colleague reach no state in `shadow`, and none
    while the flag does not list the org."""
    gold = FROM_ROWS["colleague_last"]
    _rows_env(monkeypatch, gold["input"], flag=flag, mode=mode)
    read = await _read_rows(gold["input"])
    assert _bytes(read.ctx.messages) == _bytes(gold["off"]["state"]["thread"])
    assert read.approval is None


@pytest.mark.parametrize("flag", [ORG, ""])
@pytest.mark.parametrize("case", sorted(set(FROM_ROWS) - {"owner_reply_pending"}))
async def test_the_two_readers_send_the_same_request(monkeypatch, tenant, case, flag) -> None:
    """§26.7 APR-6 item 9. ``_determine_status_of`` takes no pending reply."""
    given = FROM_ROWS[case]["input"]
    _read, verdict, sent = await _ask_rows(monkeypatch, given, flag=flag)
    fake = _rows_env(monkeypatch, given, flag=flag)
    other = await rz._determine_status_of(
        _row_db(given), ACC, SimpleNamespace(thread_id="t1", id="m9"))
    (payload,) = fake.payloads
    assert _bytes({k: payload[k] for k in ("state", "questions")}) == _bytes(sent)
    assert other == verdict
    assert getattr(other, "approval", "none") == getattr(verdict, "approval", "none")


@pytest.mark.parametrize("flag", [ORG, ""])
async def test_a_colleague_ask_is_still_forced_to_awaiting_with_no_mark(
    monkeypatch, tenant, flag,
) -> None:
    """§26.7 APR-6 item 8 and §26.3 item 6. The answer is REPLY with the mark
    at 0.9. ``write_thread_status`` forces AWAITING, so the mark is NULL.
    With the flag off, the write holds the arguments of main. DONE is not
    forced, so its mark goes to the writer."""
    given = FROM_ROWS["colleague_last"]["input"]
    read, verdict, _sent = await _ask_rows(monkeypatch, given, flag=flag)
    upsert = AsyncMock(return_value=True)
    monkeypatch.setattr(rz, "_upsert_thread_status", upsert)
    assert await rz.write_thread_status(AsyncMock(), read, verdict) == (
        "AWAITING", "Awaiting Reply")
    args, kwargs = upsert.await_args
    assert args[3] == "AWAITING"
    assert args[6].endswith("— REPLY → Awaiting (we sent last)")
    main = {"preserve_done": True, "guard": True, "seen_at": read.seen_at}
    assert kwargs == (main | {"approval": None} if flag else main)
    if flag:
        assert verdict.approval is True
        await rz.write_thread_status(AsyncMock(), read, apr.Verdict("DONE", True, False))
        assert upsert.await_args.args[3] == "DONE"
        assert upsert.await_args.kwargs["approval"] is False


def test_the_colleague_request_names_no_option_key_and_passes_the_validator() -> None:
    """The colleague form of
    ``test_the_approval_question_names_no_option_key_and_passes_the_validator``."""
    state, questions = rz._status_question(
        [{**THREAD[1], "side": "owner_organisation", "body": "b" * 1_500}] * 50,
        SECRET_OWNER, "a" * 5_000, user_sent_last=True, approval=apr.ApprovalAsk("N" * 1_000))
    assert _refusal(state, questions) is None
    assert rz._COLLEAGUE_STATUS_CLAUSE in questions["status"].instructions
    for question in questions.values():
        for key in KEYS:
            assert key not in question.instructions, (key, question.instructions)


# ── APR-6: the eval of the mark (evals/decide_vendor_compare) ──────────────

EVALS = ROOT / "evals" / "decide_vendor_compare"


def _eval_module(monkeypatch, name: str) -> Any:
    """Load an eval script by its path. ``build_bodies`` puts folders on
    ``sys.path``, so the test gives the old list back."""
    import importlib.util
    import sys

    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location(f"apr6_{name}", EVALS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _eval_cases() -> dict[str, dict[str, Any]]:
    cases = json.loads((EVALS / "cases.json").read_text(encoding="utf-8"))["cases"]
    return {c["id"]: c for c in cases if c["feature"] == "email.thread_status"}


@pytest.mark.parametrize("approval", [False, True])
def test_the_eval_bodies_are_the_requests_of_the_code(monkeypatch, approval) -> None:
    """§26.7 APR-6 items 4 and 10: each committed line is what the real
    builder makes now. With the flag off, a colleague message holds no
    recipient, as in production."""
    build = _eval_module(monkeypatch, "build_bodies")
    name = "bodies_approval.jsonl" if approval else "bodies.jsonl"
    rows = {r["case_id"]: r["body"] for r in map(
        json.loads, (EVALS / name).read_text(encoding="utf-8").splitlines())}
    for cid, case in _eval_cases().items():
        assert _bytes(build.thread_status_body(case, approval=approval)) == _bytes(rows[cid]), cid
        newest = case["thread"][-1]["side"]
        asks = approval and newest != "owner"
        assert ("approval" in rows[cid]["questions"]) is asks, cid
        if not (asks and newest == "owner_organisation"):
            assert not [m for m in rows[cid]["state"]["thread"]
                        if m["side"] == "owner_organisation"
                        and (m["to"] or m["cc"] or m["owner_cc_only"])], cid
    # The long thread keeps the customer's question, with 25 people on Cc.
    long = rows["ap23"]["state"]
    assert len(long["thread"]) == 10 and long["earlier_messages_omitted"] == 0
    assert long["thread"][0]["side"] == "other_party"


def test_the_score_reports_the_colleague_cases_on_their_own_lines(monkeypatch) -> None:
    """§26.7 APR-6 item 10. A perfect answer to each case gives the counts.
    One wrong mark shows by its case id, and the 12 cases of APR-2 stay 12."""
    score = _eval_module(monkeypatch, "score")
    cases = json.loads((EVALS / "cases.json").read_text(encoding="utf-8"))["cases"]
    colleague = [c for c in cases if str(c.get("apr_kind", "")).startswith("internal")
                 and c["feature"] == "email.thread_status"]
    assert sorted(c["labels"]["approval"] for c in colleague) == [False] * 7 + [True] * 4

    def answers(wrong: str = "", *, off: bool = False, status: dict | None = None) -> dict:
        """A perfect run. *wrong* gets the wrong mark, and *status* names
        another status for some cases. With *off*, no answer holds a mark."""
        out = {}
        for cid, case in _eval_cases().items():
            label = case["labels"]
            choice = (status or {}).get(cid, label["status"])
            got = {"status": {"choice": choice, "probabilities": {choice: 0.9}}}
            if not off and case["thread"][-1]["side"] != "owner":
                mark = label.get("approval", False) is not (cid == wrong)
                got["approval"] = {"type": "boolean", "probability": 0.9 if mark else 0.1}
            out[cid] = {"case_id": cid, "status": 200, "response": {"answers": got}}
        return out

    off = answers(off=True)
    text = score.approval_report(cases, off, answers())
    assert "mark right on the new cases   12/12" in text
    assert "colleague asks: mark right   4/4" in text
    assert "colleague mail with no ask: mark right   7/7" in text
    assert "status right with the flag off 12/12, on 12/12" in text
    assert "APR-6 pass bar (§26.7 APR-6 item 11): MET" in text

    def not_met(run: dict, *lines: str, before: dict = off) -> None:
        got = score.approval_report(cases, before, run)
        assert "APR-6 pass bar (§26.7 APR-6 item 11): NOT MET" in got
        for line in lines:
            assert line in got

    # Each part of the bar can fail on its own. A false mark on a labelled
    # case, and on th09, which has no approval label.
    not_met(answers("ap15"), "mark right on the new cases   12/12",
            "colleague mail with no ask: mark right   6/7   a false mark: ap15",
            "    a mark on a case with no ask: ap15")
    not_met(answers("th09"), "    a mark on a case with no ask: th09",
            "a mark on an old status case (no approval label): th09")
    not_met(answers("ap13"), "    an ask with no REPLY or no mark: ap13")
    # Plain colleague mail that the flag moves from AWAITING_REPLY to DONE.
    not_met(answers(status={"ap21": "DONE"}),
            "    right with the flag off, wrong with it on: ap21",
            "    another status with the flag on: ap21 AWAITING_REPLY->DONE")
    # An old case with the other party last.
    not_met(answers(status={"th01": "DONE"}), "(item 9 needs on >= off: NO)")
    # A colleague-last answer with no mark is unreadable, as in the product.
    broken = answers()
    del broken["ap15"]["response"]["answers"]["approval"]
    not_met(broken, "error ap15: unreadable", "    no readable answer: ap15")
    not_met(answers(), "    no readable answer: th01, ", before={})
    # A false mark on a case that the other party sent last fails it too.
    not_met(answers("ap11"), "    a mark on a case with no ask: ap11")
    not_met(answers("th01"), "    a mark on a case with no ask: th01")
    # A missing or refused old case fails it, in either run or in both. The
    # count of the old cases alone reads 14/14 against 14/14, or 15/15.
    fewer_off, fewer_on = answers(off=True), answers()
    del fewer_off["th01"], fewer_on["th01"]
    not_met(answers(), "    no readable answer: th01", before=fewer_off)
    not_met(fewer_on, "    no readable answer: th01")
    not_met(fewer_on, "    no readable answer: th01", before=fewer_off)
    refused = answers()
    refused["th01"] = {"case_id": "th01", "status": 502, "response": {"detail": "x"}}
    not_met(refused, "    no readable answer: th01")
