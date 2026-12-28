"""Task 6997: a rule that only tells the member never competes with a rule that
acts. Spec: ``project-docs/specs/proactive_reach.md`` §11.5.

The one-rule mode is the default of a mailbox, and it picks ONE rule for a
mail. A conversation status replaces every other match. A "Notify me" rule must
still ring in both cases, and it must not change which rule files the mail.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from gateway.routes.email.automation import engine as e
from gateway.routes.email.automation import replyzero as rz
from gateway.routes.email.automation import runner

EMAIL = {"from": "alerts@bank.test", "subject": "Your receipt", "body": "x", "to": ""}
ROW = SimpleNamespace(id="m1", thread_id="t1")


def _rule(rid: str, *actions: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"id": rid, "name": rid, "enabled": True, "automated": True, "instructions": None,
            "from_pattern": None, "to_pattern": None, "subject_pattern": None,
            "body_pattern": None, "conditional_operator": "OR", "system_type": None,
            "actions": list(actions), **kw}


RECEIPT = _rule("receipt", {"type": "LABEL", "label": "Receipt"}, subject_pattern="receipt")
TELL = _rule("tell", {"type": "NOTIFY_ME", "label": "push"}, from_pattern="bank.test")
TELL_AI = _rule("tell-ai", {"type": "NOTIFY_ME", "label": "push"}, instructions="the bank writes")


@pytest.fixture
def box(monkeypatch):
    """A mailbox: ``box.rules``, ``box.patterns`` and the asks of the model."""
    b = SimpleNamespace(rules=[], patterns={}, asked=[], fits=set())

    async def pick(email: Any, rules: list[dict[str, Any]], **kw: Any) -> Any:
        b.asked.append([r["id"] for r in rules])
        return [{"index": i, "reason": "fits"} for i, r in enumerate(rules) if r["id"] in b.fits]

    async def pick_one(email: Any, rules: list[dict[str, Any]], **kw: Any) -> Any:
        return next(iter(await pick(email, rules)), None)

    async def load(db: Any, aid: str) -> Any:
        return b.rules

    async def patterns(db: Any, aid: str) -> Any:
        return b.patterns

    for name, fn in {
        "_load_rules": load, "_load_rule_patterns": patterns, "_llm_pick_rules": pick,
        "_llm_pick_rule": pick_one, "_load_rule_guidance": AsyncMock(return_value={}),
        "_fetch_sender_history": AsyncMock(return_value=[]),
        "_decide_member": AsyncMock(return_value=None),
        "_is_reply_candidate": AsyncMock(return_value=(True, "")),
    }.items():
        monkeypatch.setattr(e, name, fn)
    monkeypatch.setattr(rz, "read_status_first", AsyncMock(return_value=None))
    monkeypatch.setattr(rz, "_thread_is_conversation", AsyncMock(return_value=False))
    monkeypatch.setattr(rz, "status_before_match", AsyncMock(return_value=None))
    return b


async def _job(box: Any) -> tuple[list[str], list[str]]:
    """The rules that act and the rules that tell, as the job asks them."""
    plan = await e.read_classification(None, "acc", ROW, EMAIL)
    acts = await e.ask_rule_match(plan.match)
    tells = await e.ask_tells(plan.tells)
    return [m["rule"]["id"] for m in acts], [m["rule"]["id"] for m in tells]


@pytest.mark.parametrize("tell", [TELL, TELL_AI], ids=["literal", "ai"])
async def test_it_rings_beside_the_one_rule_that_files_the_mail(box, tell) -> None:
    box.rules, box.fits = [RECEIPT, tell], {"tell-ai"}
    assert await _job(box) == (["receipt"], [tell["id"]])


async def test_a_learned_sender_does_not_silence_it(box) -> None:
    box.rules = [RECEIPT, TELL]
    box.patterns = {"receipt": {"include": [("FROM", "alerts@bank.test")], "exclude": []}}
    assert await _job(box) == (["receipt"], ["tell"])


async def test_each_rule_that_tells_rings_and_only_the_ones_that_fit(box) -> None:
    other = _rule("other", {"type": "NOTIFY_ME", "label": "push"}, from_pattern="shop.test")
    box.rules, box.fits = [TELL, TELL_AI, other], {"tell-ai"}
    assert await _job(box) == ([], ["tell", "tell-ai"])


async def test_a_rule_that_tells_never_reaches_the_ask_of_the_winner(box) -> None:
    ai = _rule("ai", {"type": "ARCHIVE"}, instructions="a promotion")
    box.rules, box.fits = [ai, TELL_AI], {"ai", "tell-ai"}
    assert await _job(box) == (["ai"], ["tell-ai"])
    assert box.asked == [["ai"], ["tell-ai"]]


async def test_a_mailbox_with_no_such_rule_pays_nothing_more(box) -> None:
    box.rules = [RECEIPT, _rule("both", {"type": "LABEL"}, {"type": "NOTIFY_ME"})]
    plan = await e.read_classification(None, "acc", ROW, EMAIL)
    assert plan.tells is None and box.asked == []


async def test_the_status_of_a_conversation_does_not_silence_it(box, monkeypatch) -> None:
    """The manual run of one mail. The thread status takes the place of Receipt."""
    box.rules = [RECEIPT, TELL]
    seen: list[Any] = []

    async def resolver(db: Any, aid: str, row: Any, matches: list[Any], **kw: Any) -> Any:
        seen.append([m["rule"]["id"] for m in matches])
        return [{"rule": _rule("reply", {"type": "LABEL"}), "reason": "thread"}]

    monkeypatch.setattr(rz, "resolve_conversation_status_matches", resolver)
    got = await e.classify_matches(None, "acc", ROW, EMAIL)
    assert seen == [["receipt"]] and [m["rule"]["id"] for m in got] == ["reply", "tell"]


async def test_a_preview_shows_the_rule_that_acts_else_the_one_that_tells(box) -> None:
    box.rules = [RECEIPT, TELL]
    assert (await e._match_email_to_rule(None, "acc", EMAIL))["rule"]["id"] == "receipt"
    box.rules = [TELL]
    assert (await e._match_email_to_rule(None, "acc", EMAIL))["rule"]["id"] == "tell"


async def test_a_status_rule_with_only_a_notice_stays_the_status_rule() -> None:
    assert e.tells_only(TELL)
    assert not e.tells_only({**TELL, "name": "Reply", "system_type": "REPLY"})
    assert not e.tells_only(_rule("empty"))


async def test_with_the_ai_down_the_mail_is_still_filed(box, monkeypatch) -> None:
    async def down(*a: Any, **kw: Any) -> Any:
        raise e.LLMUnavailable("no credits")

    box.rules = [RECEIPT, TELL, TELL_AI]
    monkeypatch.setattr(e, "_llm_pick_rules", down)
    plan = await e.read_classification(None, "acc", ROW, EMAIL)
    assert [m["rule"]["id"] for m in await e.ask_rule_match(plan.match)] == ["receipt"]
    got = await e.ask_tells(plan.tells, filed=True)
    assert [(m["rule"]["id"], m.get("suppressed")) for m in got] == [
        ("tell", None), ("tell-ai", e.UNANSWERED)]
    assert "the AI gave no answer" in runner._suppressed_reason(e.UNANSWERED)
    with pytest.raises(e.LLMUnavailable):  # nothing files it, so a later run asks again
        await e.ask_tells(plan.tells)


async def test_a_run_over_past_mail_asks_no_rule_that_tells(box) -> None:
    box.rules, box.fits = [TELL_AI], {"tell-ai"}
    assert await e._match_email_to_rule(None, "acc", EMAIL, tells=False) is None
    assert box.asked == []


@pytest.mark.parametrize(("rules", "asks"), [([TELL], True), ([], True), ([RECEIPT, TELL], False)])
async def test_the_cold_check_runs_unless_a_rule_files_the_mail(monkeypatch, rules, asks) -> None:
    cold = AsyncMock(return_value="cold")
    monkeypatch.setattr(runner, "read_cold_check", cold)
    monkeypatch.setattr(runner.mark_done, "thread_is_held", AsyncMock(return_value=False))
    monkeypatch.setattr(runner, "plan_run", AsyncMock(return_value=SimpleNamespace()))
    run = await runner._plan_split(None, None, "acc", ROW, EMAIL, [{"rule": r} for r in rules],
                                   apply=True, cold_blocker="LABEL")
    assert (run.cold is not None) is asks

    done: list[str] = []
    monkeypatch.setattr(runner, "_apply_and_log_match", AsyncMock(return_value=None))
    monkeypatch.setattr(runner, "_maybe_block_cold",
                        AsyncMock(side_effect=lambda *a: done.append("cold")))
    run.recheck_hold, run.at_end, run.pmid = AsyncMock(), AsyncMock(), "p1"
    row = SimpleNamespace(id="m1", thread_id="t1", subject="s")
    await runner._apply_matches(
        None, None, row, {}, EMAIL, [{"rule": r} for r in rules], apply=True, dry_run=False,
        about="", forms=None, account_user="u", account_id="acc", run=run)
    assert done == (["cold"] if asks else [])


async def test_the_apply_teaches_the_winner_and_never_pins_a_sender_to_a_tell(monkeypatch) -> None:
    """With a pin, each later mail of the sender would ring."""
    soles: list[tuple[str, bool]] = []

    async def one(db: Any, p: Any, r: Any, f: Any, em: Any, match: Any, *a: Any,
                  sole_match: bool, run: Any) -> None:
        soles.append((match["rule"]["id"], sole_match))

    monkeypatch.setattr(runner, "_apply_and_log_match", one)
    run = SimpleNamespace(recheck_hold=AsyncMock(), cold=None)
    await runner._apply_matches(
        None, None, ROW, {}, EMAIL, [{"rule": RECEIPT}, {"rule": TELL}], apply=True,
        dry_run=False, about="", forms=None, account_user="u", account_id="acc", run=run)
    assert soles == [("receipt", True), ("tell", True)]
    monkeypatch.undo()

    monkeypatch.setattr(runner, "_apply_rule_actions", AsyncMock(return_value=["NOTIFY_ME"]))
    monkeypatch.setattr(runner, "log_execution", AsyncMock())
    db = AsyncMock()
    db.execute.return_value.scalar = lambda: "p1"
    row = SimpleNamespace(id="m1", thread_id="t1", provider_message_id="p1", subject="s")
    pins = [await runner._apply_and_log_match(
        db, None, row, {"email": "a@bank.test"}, EMAIL,
        {"rule": rule, "reason": "x", "source": "ai"}, True, "", None, "u", "acc")
        for rule in ({**RECEIPT, "name": "Newsletter"}, {**TELL, "name": "Newsletter"})]
    assert pins[0] is not None and pins[1] is None
