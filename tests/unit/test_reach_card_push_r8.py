"""NDG-5 (task 7007), R8: an interrupt card of My Day sends a web push.

Spec: ``project-docs/specs/proactive_reach.md`` §19.1.

The world is ``test_interrupt_push_r8.ask``: a phase-4 promoted scratch database,
the non-privileged app role (so FORCE RLS binds), two orgs, and a fake push
service whose payloads a test decrypts. The card is real: a mention on a real
task, through the real providers of the feed. Only ``loop.resolve`` is fake, so a
test chooses the grants of the member. The batch window lives on the clock of the
database, so :func:`_window_over` moves the last push back.

Run (one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_reach_card_push_r8.py -v -rs

**The mutations (R7).** Each one turns the named test red.

* M1. ``push_channel.read_facts``: take the card branch before ``_held_back``.
  ``test_r8_the_cap_is_the_one_cap`` and ``test_r8_a_card_in_quiet_hours_sends_nothing_then_or_later``.
* M2. ``card_push.read_facts``: drop ``window_ends``.
  ``test_r8_the_window_holds_the_next_cards_and_one_push_takes_them``.
* M3. ``card_push.read_facts``: join no other row. The same test.
* M4. ``card_push._live``: take the card from the row and not from the feed.
  ``test_r8_a_closed_item_or_a_lost_grant_sends_nothing``.
* M5. ``card_push._plan``: drop the baseline.
  ``test_r8_the_first_pass_sends_nothing``.
* M6. ``card_push.why_not``: drop the ``bell`` rule.
  ``test_r8_the_bell_push_keeps_its_own_items``.
* M7. ``outbox._PLANNED_PUSHES_SQL``: let the card rows in.
  ``test_r8_the_reminder_loop_never_sends_a_card``.
* M8. ``pause.end_batch``: pass no cards to ``_waits``.
  ``test_r8_the_batch_after_a_pause_counts_the_cards_that_wait``.
* M10. ``card_push.run_org``: start each tick at the first member.
  ``test_r8_each_member_of_a_big_org_gets_a_turn``.
* M11. ``card_push.read_facts``: drop ``mailed``.
  ``test_r8_an_email_that_a_rule_pushed_sends_no_second_push``.
* M12. ``card_push._from_before``: answer False.
  ``test_r8_an_old_card_behind_the_row_limit_sends_nothing``.
* M13. ``card_push._plan``: drop the gap. ``test_r8_a_second_flip_sends_no_old_card``.
* M15. ``card_push._from_before``: drop the kind rule.
  ``test_r8_a_new_mention_on_an_old_task_still_pushes``.
* M16. ``card_push.member_pass``: mark the whole pass as background.
  ``test_r8_the_read_is_background_work_and_the_send_is_not``.
* M17, M18. ``pause.end_batch``: drop ``unmailed``, or count each id of a row.
  ``test_r8_the_batch_after_a_pause_leaves_out_a_pushed_email_and_a_closed_item``.
* M19. ``card_push.read_facts``: read ``hide`` of My Day only.
  ``test_r8_hide_details_of_reach_hides_a_card_too``.
* M20. ``card_push.read_facts``: join a paused card to an asked alert.
  ``test_r8_a_block_alert_in_a_pause_takes_no_paused_card_along``.
* M21. ``outbox._WINDOW_ENDS_SQL``: do not count a push in flight.
  ``test_r8_a_push_that_another_step_sends_now_opens_the_window``.
* M22. ``outbox._DUE_CARDS_SQL``: drop the member.
  ``test_r8_the_pass_of_one_member_leaves_the_card_of_another``.
* M9. ``card_push.allowed``: answer True. ``test_r8_the_flag_gates_both_steps``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from gateway.reach import card_push, item_link, loop, outbox, pause, push_channel, push_message
from gateway.routes.shell import feed, needs, state
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_interrupt_push_r8 import _notify, ask  # noqa: F401
from tests.unit.test_reach_push import (  # noqa: F401
    ALICE,
    BOB,
    CAROL,
    _in_org,
    _org_name,
    _outbox,
    _payloads,
    _send,
    _utc,
    world,
)
from tests.unit.test_shell_needs_r8 import _task

pytestmark = _DB_GATE

FEATURES = ("feature:projects", "feature:tasks", "feature:chat")
AT = _utc(10, 10)


@pytest.fixture
def w(ask, monkeypatch):  # noqa: F811
    """``ask`` with the card push on and the bell push off, and the grants of each
    member in ``features``."""
    for name, value in (("push_interrupts_orgs", ""), ("reach_card_push_orgs", "*"),
                        ("reach_pause_orgs", "*")):
        monkeypatch.setattr(get_settings(), name, value)
    for mod, name in ((needs, "PROVIDER_TIMEOUT_S"), (needs, "TOTAL_BUDGET_S"),
                      (feed, "FEED_PROVIDER_TIMEOUT_S"), (feed, "FEED_BUDGET_S"),
                      (feed, "FEED_TOTAL_S"), (state, "STATE_TIMEOUT_S"),
                      (card_push, "LOOK_TIMEOUT_S")):
        monkeypatch.setattr(mod, name, 60.0)
    ask.features = list(FEATURES)

    async def resolve(org: str, member: str) -> Any:
        return UserContext(email=member, role=UserRole.EMPLOYEE, organization_id=org,
                           access=build_access(ask.features, roles=["member"]))

    monkeypatch.setattr(loop, "resolve", resolve)
    ask.extra = []
    yield ask
    with ask.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_notifications WHERE task_id = ANY(CAST(:t AS uuid[]))"),
                  {"t": ask.extra})
        c.execute(text("DELETE FROM pm_tasks WHERE id = ANY(CAST(:t AS uuid[]))"),
                  {"t": ask.extra})


def _pass(w: Any, member: str = ALICE, at: datetime = AT, org: str | None = None) -> str:
    org = org or w.p.org_b
    return _in_org(w, org, lambda: card_push.member_pass(org, member.lower(), at))


def _sql(w: Any, sql: str, **kw: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(sql), kw)


def _more(w: Any, title: str, number: int, **late: Any) -> str:
    """One more task of org B, that each member opens."""
    with w.p.admin_engine.begin() as c:
        lane = c.execute(text("SELECT status_id::text FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                         {"t": w.task_b}).scalar_one()
        task = _task(c, org=w.p.org_b, project=w.projects[0], lane=lane, title=title,
                     number=number, **{"due": None, "assignee": None, **late})
    w.extra.append(task)
    return str(task)


def _mention(w: Any, task: str, monkeypatch: Any, member: str = ALICE,
             org: str | None = None) -> None:
    _notify(w, org or w.p.org_b, task, [member], AT, monkeypatch, kind="mention")


def _cards(w: Any, member: str = ALICE) -> list[Any]:
    """The rows of the cards, without the row of the first pass."""
    return [r for r in _outbox(w, member.lower()) if r.dedupe_key.startswith("card:")
            and not r.dedupe_key.startswith("card:start:")]


def _states(w: Any, member: str = ALICE) -> list[tuple[str, str | None]]:
    return [(r.state, r.reason) for r in _cards(w, member)]


def _window_over(w: Any) -> None:
    _sql(w, "UPDATE reach_outbox SET sent_at = now() - interval '16 minutes' WHERE state = 'sent'")
    _sql(w, "UPDATE reach_outbox SET not_before = now() WHERE reason = 'window'")


def test_r8_a_mention_pushes_once_and_opens_its_item(w, monkeypatch) -> None:
    """The DONE WHEN of the task. The push says what happened and what is ready. It
    opens the one item, and a second pass sends nothing more."""
    assert _pass(w) == "baseline"
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w) == "sent"
    [row] = _cards(w)
    assert (row.org, row.channel, row.kind, row.state) == (
        w.p.org_b, "web_push", "interrupt", "sent")
    assert row.body == "interrupt" and row.signal_ids == [f"tasks:{w.task_b}"]
    [got] = _payloads(w, ALICE)
    key = item_link.item_key(f"tasks:{w.task_b}")
    assert got["url"] == f"/open?item={key}&org={w.p.org_b}"
    assert got["title"].endswith("mentioned you on: Ship the Acme deal")
    assert got["body"] == (
        f"{push_message.CARD_DEFAULT_WORDS} · {_org_name(w, w.p.org_b)}")
    assert "actions" not in got
    # The route of the link finds the item among the messages of this member only.
    for member, want in ((ALICE, f"tasks:{w.task_b}"), (BOB, None)):
        assert _in_org(w, w.p.org_b, lambda m=member: outbox.signal_of_key(
            w.p.org_b, m.lower(), key)) == want
    _window_over(w)
    assert _pass(w) == "nothing"
    assert len(_payloads(w, ALICE)) == 1 and _payloads(w, BOB) == []


def test_r8_the_first_pass_sends_nothing(w, monkeypatch) -> None:
    """A flip of the flag sends no burst of old cards, then or later."""
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w) == "baseline"
    assert _states(w) == [("skipped", "baseline")]
    assert _pass(w) == "nothing"
    assert _payloads(w, ALICE) == []


def test_r8_the_window_holds_the_next_cards_and_one_push_takes_them(w, monkeypatch) -> None:
    """Two cards in the 15 minutes after a push wait. Then one push takes both, it
    opens My Day, and it counts once."""
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w) == "sent"
    for n, title in enumerate(("Second deal", "Third deal")):
        _mention(w, _more(w, title, 9100 + n), monkeypatch)
    assert _pass(w) == "waits,waits"
    assert _states(w)[1:] == [("planned", "window")] * 2
    assert _pass(w) == "nothing"  # before the end, no pass takes them
    assert len(_payloads(w, ALICE)) == 1

    _window_over(w)
    assert _pass(w) == "sent,held"
    assert set(_states(w)[1:]) == {("sent", None), ("skipped", "batched")}
    got = _payloads(w, ALICE)[-1]
    assert got["url"] == f"/?org={w.p.org_b}" and got["title"] == "2 things need you"
    assert "and 1 more" in got["body"]
    [both] = [r for r in _cards(w) if len(r.signal_ids) == 2]
    assert both.state == "sent"


def test_r8_a_bell_push_opens_the_window_too(w, monkeypatch) -> None:
    """One budget and one window for both interrupt pushes."""
    _pass(w)
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
    _notify(w, w.p.org_b, w.task_b, [ALICE], AT, monkeypatch)
    assert dict(_send(w, w.p.org_b, AT)) == {"push_sent": 1}
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "")
    _mention(w, _more(w, "Second deal", 9110), monkeypatch)
    assert "waits" in _pass(w)
    assert len(_payloads(w, ALICE)) == 1


def test_r8_the_cap_is_the_one_cap(w, monkeypatch) -> None:
    """The bell pushes and the card pushes share ``REACH_DAILY_CAP``, 3 here. The
    card past the cap sends nothing, now or later."""
    _pass(w)
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
    for _ in range(2):
        _notify(w, w.p.org_b, w.task_b, [ALICE], AT, monkeypatch)
    assert dict(_send(w, w.p.org_b, AT)) == {"push_sent": 2}
    _sql(w, "UPDATE pm_notifications SET read_at = now() WHERE recipient = :m", m=ALICE.lower())
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "")
    _window_over(w)
    _mention(w, _more(w, "Third deal", 9120), monkeypatch)
    assert _pass(w) == "sent"
    _window_over(w)
    _mention(w, _more(w, "Fourth deal", 9121), monkeypatch)
    assert _pass(w) == "capped"
    assert len(_payloads(w, ALICE)) == 3
    assert _pass(w) == "nothing"


def test_r8_a_card_in_quiet_hours_sends_nothing_then_or_later(w, monkeypatch) -> None:
    """Alice's day is 07:00 to 22:00 UTC."""
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w, at=_utc(10, 23)) == "quiet"
    assert _pass(w, at=_utc(11, 10)) == "nothing"
    assert _states(w) == [("skipped", "quiet")] and _payloads(w, ALICE) == []


def _waiting_card(w: Any, monkeypatch: Any) -> None:
    """One planned card that waits for the window, then the window ends."""
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    _sql(w, "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, "
            "dedupe_key, body, state, sent_at, local_date) VALUES (CAST(:o AS uuid), :m, "
            "'web_push', 'interrupt', 'interrupt:old', 'interrupt', 'sent', now(), '2099-03-09')",
         o=w.p.org_b, m=ALICE.lower())
    assert _pass(w) == "waits"
    _window_over(w)


def _close(w: Any) -> None:
    _sql(w, "UPDATE pm_notifications SET read_at = now() WHERE recipient = :m", m=ALICE.lower())


def _revoke(w: Any) -> None:
    _sql(w, "DELETE FROM pm_project_grants WHERE project_id = CAST(:p AS uuid)", p=w.projects[0])


def _no_feature(w: Any) -> None:
    w.features.remove("feature:projects")
    w.features.remove("feature:tasks")


@pytest.mark.parametrize("change", [_close, _revoke, _no_feature])
def test_r8_a_closed_item_or_a_lost_grant_sends_nothing(
        w, monkeypatch, change: Callable[[Any], None]) -> None:
    """The card waited for the window. The send reads the item again."""
    _waiting_card(w, monkeypatch)
    change(w)
    assert _pass(w) == "closed"
    assert _states(w) == [("skipped", "closed")] and _payloads(w, ALICE) == []


def test_r8_an_item_that_still_waits_goes_after_the_window(w, monkeypatch) -> None:
    """The control of the test above."""
    _waiting_card(w, monkeypatch)
    assert _pass(w) == "sent" and len(_payloads(w, ALICE)) == 1


def test_r8_a_card_that_the_member_saw_or_put_aside_sends_nothing(w, monkeypatch) -> None:
    _waiting_card(w, monkeypatch)
    real = loop.snapshot

    async def seen(*a: Any, **k: Any) -> Any:
        snap = await real(*a, **k)
        for card in snap.cards:
            card["state"] = "seen"
        return snap

    monkeypatch.setattr(loop, "snapshot", seen)
    assert _pass(w) == "seen" and _payloads(w, ALICE) == []


def test_r8_a_feed_with_a_failed_source_changes_nothing(w, monkeypatch) -> None:
    """A card that is missing from a broken read is not closed."""
    from dataclasses import replace

    _waiting_card(w, monkeypatch)
    real = loop.snapshot

    async def broken(*a: Any, **k: Any) -> Any:
        return replace(await real(*a, **k), cards=[], complete=False)

    monkeypatch.setattr(loop, "snapshot", broken)
    assert _pass(w) == "incomplete"
    assert _states(w)[0][0] == "planned"
    monkeypatch.setattr(loop, "snapshot", real)
    assert _pass(w) == "sent"


def test_r8_a_row_that_waited_too_long_expires(w, monkeypatch) -> None:
    """The time counts from the plan, so the window never keeps a row alive."""
    _waiting_card(w, monkeypatch)
    _sql(w, "UPDATE reach_outbox SET created_at = now() - interval '5 hours' "
            "WHERE state = 'planned'")
    assert _pass(w) == "expired" and _payloads(w, ALICE) == []


def test_r8_the_bell_push_keeps_its_own_items(w, monkeypatch) -> None:
    """With ``PUSH_INTERRUPTS_ORGS`` on, a mention has its bell push and no second."""
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w) == "bell"
    assert dict(_send(w, w.p.org_b, AT)) == {"push_sent": 1}
    assert len(_payloads(w, ALICE)) == 1


def test_r8_the_reminder_loop_never_sends_a_card(w, monkeypatch) -> None:
    """It holds no feed, so it must leave the row for the card pass."""
    _waiting_card(w, monkeypatch)
    assert not _send(w, w.p.org_b, AT)
    assert _states(w)[0][0] == "planned"
    assert _pass(w) == "sent"


def test_r8_the_batch_after_a_pause_counts_the_cards_that_wait(w, monkeypatch) -> None:
    """Two cards in a pause send nothing. One closes. The end says one thing."""
    b = w.p.org_b
    _pass(w)
    _in_org(w, b, lambda: pause.store_pause(b, ALICE, "2h", AT))
    other = _more(w, "Second deal", 9130)
    _mention(w, w.task_b, monkeypatch)
    _mention(w, other, monkeypatch)
    assert _pass(w) == "paused,paused"
    assert _payloads(w, ALICE) == []
    _sql(w, "UPDATE pm_notifications SET read_at = now() WHERE task_id = CAST(:t AS uuid)",
         t=other)
    _sql(w, "UPDATE reach_outbox SET not_before = now() WHERE reason = 'paused'")
    counts = _send(w, b, AT + timedelta(hours=2, minutes=1))
    assert counts["push_sent"] == 1
    [got] = _payloads(w, ALICE)
    assert got["title"] == "1 thing needs you" and got["url"] == f"/?org={b}"
    assert _states(w) == [("skipped", "batched")] * 2


def test_r8_the_batch_after_a_pause_leaves_out_a_pushed_email_and_a_closed_item(
        w, monkeypatch) -> None:
    """One held row joined two items, and one closed. Another row is an email that a
    rule pushed in the pause. One thing waits."""
    b = w.p.org_b
    _pass(w)
    other, mail = _more(w, "Second deal", 9170), _more(w, "An email", 9171)
    for task in (w.task_b, other, mail):
        _mention(w, task, monkeypatch)
    _in_org(w, b, lambda: pause.store_pause(b, ALICE, "2h", AT))
    assert _pass(w) == "paused,paused,paused"
    _sql(w, "UPDATE reach_outbox SET signal_ids = ARRAY[:a, :b] WHERE signal_ids = ARRAY[:a]",
         a=f"tasks:{w.task_b}", b=f"tasks:{other}")
    _sql(w, "UPDATE reach_outbox SET state = 'skipped', reason = 'batched' "
            "WHERE signal_ids = ARRAY[:b]", b=f"tasks:{other}")
    _sql(w, "UPDATE pm_notifications SET read_at = now() WHERE task_id = CAST(:t AS uuid)",
         t=other)
    _sql(w, "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, signal_ids, "
            "dedupe_key, body, state, sent_at, local_date) VALUES (CAST(:o AS uuid), :m, "
            "'web_push', 'interrupt', '{email:m-2}', 'mail:m-2:r', 'mail', 'sent', now(), "
            "'2099-03-10')", o=b, m=ALICE.lower())
    real = loop.snapshot

    async def with_mail(*a: Any, **k: Any) -> Any:
        snap = await real(*a, **k)
        for card in snap.cards:
            if card["signal_id"] == f"tasks:{mail}":
                card["facts"] = {**card["facts"], "message_id": "m-2"}
        return snap

    monkeypatch.setattr(loop, "snapshot", with_mail)
    _sql(w, "UPDATE reach_outbox SET not_before = now() WHERE reason = 'paused'")
    assert _send(w, b, AT + timedelta(hours=2, minutes=1))["push_sent"] == 1
    assert _payloads(w, ALICE)[-1]["title"] == "1 thing needs you"


def test_r8_a_member_who_hides_the_details_gets_no_word_of_the_card(w, monkeypatch) -> None:
    _sql(w, "UPDATE user_settings SET my_day_prefs = CAST(:v AS jsonb) WHERE user_id = :u",
         v=json.dumps({"hide_push_details": True}), u=ALICE)
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w) == "sent"
    [got] = _payloads(w, ALICE)
    assert got["title"] == push_message.HIDDEN_INTERRUPT_TITLE
    assert got["body"] == _org_name(w, w.p.org_b) and "Acme" not in str(got)


def test_r8_the_flag_gates_both_steps(w, monkeypatch) -> None:
    """Off for the org after the plan: the row ends, and nothing goes. With the flag
    empty, a tick reads no org."""
    _waiting_card(w, monkeypatch)
    monkeypatch.setattr(get_settings(), "reach_card_push_orgs", w.p.org_a)
    assert _pass(w) == "off" and _payloads(w, ALICE) == []

    monkeypatch.setattr(get_settings(), "reach_card_push_orgs", "")
    asked = []

    async def orgs() -> list[str]:
        asked.append(1)
        return []

    monkeypatch.setattr("gateway.reminders.loop._orgs", orgs)
    assert _in_org(w, w.p.org_b, card_push.run_tick) == {} and not asked


def test_r8_a_tick_serves_each_org_alone_and_only_members_with_a_device(
        w, monkeypatch) -> None:
    """Carol is in org A. Bob lost his device. The mark gives each member one read."""
    turns: list[tuple[str, str]] = []

    async def turn(org: str, member: str) -> bool:
        turns.append((org, member))
        return turns.count((org, member)) == 1

    monkeypatch.setattr(card_push, "_turn_of", turn)
    monkeypatch.setattr(get_settings(), "reach_card_push_orgs", f"{w.p.org_a},{w.p.org_b}")
    _sql(w, "DELETE FROM push_subscriptions WHERE member_email = :m", m=BOB)
    card_push._stopping.clear()
    got = _in_org(w, w.p.org_b, lambda: card_push.run_tick(AT))
    assert got[w.p.org_a] == {CAROL.lower(): "baseline"}
    assert got[w.p.org_b][ALICE.lower()] == "baseline"
    assert BOB.lower() not in got[w.p.org_b]
    again = _in_org(w, w.p.org_b, lambda: card_push.run_tick(AT))
    assert again == {w.p.org_a: {}, w.p.org_b: {}}


def test_r8_two_workers_send_each_card_once(w, monkeypatch) -> None:
    """Two rows wait, so each worker can claim one and join the other."""
    _waiting_card(w, monkeypatch)
    _mention(w, _more(w, "Second deal", 9140), monkeypatch)
    b = w.p.org_b

    async def both() -> list[str]:
        return list(await asyncio.gather(*(card_push.member_pass(b, ALICE.lower(), AT)
                                           for _ in range(2))))

    got = _in_org(w, b, both)
    assert sum(g.count("sent") for g in got) == 1, got
    assert len(_payloads(w, ALICE)) == 1


def test_r8_each_member_of_a_big_org_gets_a_turn(w, monkeypatch) -> None:
    """A tick has time for one member, and the marks ended before the next tick.
    Three ticks still read all three members of org B."""
    read: list[str] = []
    over = [False]

    async def turn(org: str, member: str) -> bool:
        return True

    async def one_pass(org: str, member: str, now: Any) -> str:
        read.append(member)
        over[0] = True
        return "nothing"

    monkeypatch.setattr(card_push, "_turn_of", turn)
    monkeypatch.setattr(card_push, "member_pass", one_pass)
    monkeypatch.setattr(card_push, "PARALLEL", 1)
    card_push._last_member.clear()
    for _ in range(3):
        over[0] = False
        _in_org(w, w.p.org_b, lambda: card_push.run_org(w.p.org_b, lambda: over[0]))
    assert len(set(read)) == 3, read


def test_r8_an_email_that_a_rule_pushed_sends_no_second_push(w, monkeypatch) -> None:
    """The mail card names the message that ``mail_push`` already sent."""
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    real = loop.snapshot

    async def with_mail(*a: Any, **k: Any) -> Any:
        snap = await real(*a, **k)
        for card in snap.cards:
            card["facts"] = {**card["facts"], "message_id": "m-1"}
        return snap

    monkeypatch.setattr(loop, "snapshot", with_mail)
    _sql(w, "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, signal_ids, "
            "dedupe_key, body, state, sent_at, local_date) VALUES (CAST(:o AS uuid), :m, "
            "'web_push', 'interrupt', '{email:m-1}', 'mail:m-1:r', 'mail', 'sent', now(), "
            "'2099-03-10')", o=w.p.org_b, m=ALICE.lower())
    assert _pass(w) == "mail" and _payloads(w, ALICE) == []


@pytest.mark.parametrize(("capped", "want"), [(True, "nothing"), (False, "sent")])
def test_r8_an_old_card_behind_the_row_limit_sends_nothing(w, monkeypatch, capped, want) -> None:
    """The source cut its rows at the first pass. An older card that comes up later
    is no news. A source that cut nothing gives a real new card."""
    from dataclasses import replace

    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    real = loop.snapshot

    async def late(*a: Any, **k: Any) -> Any:
        snap = await real(*a, **k)
        sources = set()
        for card in snap.cards:
            card.update(at="2020-01-01T00:00:00+00:00", kind="approval", folded=[])
            sources.add(card.get("source") or card["app"])
        return replace(snap, capped=frozenset(sources) if capped else frozenset())

    monkeypatch.setattr(loop, "snapshot", late)
    assert _pass(w) == want


def test_r8_a_new_mention_on_an_old_task_still_pushes(w, monkeypatch) -> None:
    """The source cut its rows, and the task was due before the first pass. The
    mention folds under it, and it is news."""
    from dataclasses import replace

    _pass(w)
    task = _more(w, "An old deal", 9180, due=datetime(2020, 1, 1, tzinfo=UTC),
                 assignee=ALICE.lower())
    _mention(w, task, monkeypatch)
    real, kinds = loop.snapshot, []

    async def cut(*a: Any, **k: Any) -> Any:
        snap = await real(*a, **k)
        kinds.extend((c["kind"], c["folded"]) for c in snap.cards)
        return replace(snap, capped=frozenset(
            str(c.get("source") or c["app"]) for c in snap.cards))

    monkeypatch.setattr(loop, "snapshot", cut)
    assert _pass(w) == "sent"
    assert kinds == [("overdue", ["notification"])]


def test_r8_the_read_is_background_work_and_the_send_is_not(w, monkeypatch) -> None:
    """A send that waits for a background slot after the push went would go twice."""
    from acb_common import db as pool
    from gateway.push import sender

    seen: dict[str, bool] = {}
    snapshot, send = loop.snapshot, sender.send_to_member

    async def read(*a: Any, **k: Any) -> Any:
        seen["read"] = pool._BACKGROUND.get()
        return await snapshot(*a, **k)

    async def post(*a: Any, **k: Any) -> Any:
        seen["send"] = pool._BACKGROUND.get()
        return await send(*a, **k)

    _waiting_card(w, monkeypatch)
    monkeypatch.setattr(loop, "snapshot", read)
    monkeypatch.setattr(sender, "send_to_member", post)
    assert _pass(w) == "sent" and seen == {"read": True, "send": False}


def test_r8_hide_details_of_reach_hides_a_card_too(w, monkeypatch) -> None:
    """The Reach setting alone hides the item, with no My Day setting."""
    _sql(w, "UPDATE user_settings SET reach_prefs = CAST(:v AS jsonb) WHERE user_id = :u",
         v=json.dumps({"hide": True}), u=ALICE)
    _waiting_card(w, monkeypatch)
    assert _pass(w) == "sent"
    [got] = _payloads(w, ALICE)
    assert "Acme deal" not in str(got) and "mentioned" not in str(got)


def test_r8_a_block_alert_in_a_pause_takes_no_paused_card_along(w, monkeypatch) -> None:
    """An asked alert goes out in a pause. The other card stays held."""
    from gateway.reach import exceptions

    b = w.p.org_b
    _pass(w)
    other = _more(w, "Second deal", 9230)
    _in_org(w, b, lambda: pause.store_pause(b, ALICE, "2h", AT))
    for task in (w.task_b, other):
        _mention(w, task, monkeypatch)
    real, due = loop.interrupt_cards, outbox.due_cards

    async def asked(*a: Any, **k: Any) -> Any:
        cards = await real(*a, **k)
        for card in cards:
            if card["signal_id"] == f"tasks:{w.task_b}":
                card[exceptions.RULE_KEY] = exceptions.ASKED_RULE
        return cards

    async def alert_first(org: str, member: str) -> list[str]:
        ids = await due(org, member)
        with w.p.admin_engine.begin() as conn:
            asks = set(conn.execute(text("SELECT id::text FROM reach_outbox "
                                         "WHERE dedupe_key LIKE 'card:ask:%'")).scalars())
        return sorted(ids, key=lambda i: str(i) not in asks)

    monkeypatch.setattr(loop, "interrupt_cards", asked)
    monkeypatch.setattr(outbox, "due_cards", alert_first)
    assert _pass(w) == "sent,paused"
    [got] = _payloads(w, ALICE)
    assert got["url"].startswith("/open?item=") and "Second" not in str(got)


def test_r8_a_push_that_another_step_sends_now_opens_the_window(w, monkeypatch) -> None:
    _waiting_card(w, monkeypatch)
    _sql(w, "INSERT INTO reach_outbox (organization_id, member_email, channel, kind, dedupe_key, "
            "body, state, reason, sent_at, local_date) VALUES (CAST(:o AS uuid), :m, 'web_push', "
            "'interrupt', 'interrupt:fly', 'interrupt', 'planned', 'sending', now(), "
            "'2099-03-10')", o=w.p.org_b, m=ALICE.lower())
    assert _pass(w) == "waits" and _payloads(w, ALICE) == []


def test_r8_the_pass_of_one_member_leaves_the_card_of_another(w, monkeypatch) -> None:
    _pass(w)
    _pass(w, BOB)
    _mention(w, w.task_b, monkeypatch)
    _mention(w, w.task_b, monkeypatch, member=BOB)
    real = push_channel.send_one

    async def nothing(*_a: Any, **_k: Any) -> str:
        return "not now"

    monkeypatch.setattr(push_channel, "send_one", nothing)
    _pass(w, BOB)
    monkeypatch.setattr(push_channel, "send_one", real)
    assert _pass(w) == "sent" and _states(w, BOB) == [("planned", None)]
    assert _pass(w, BOB) == "sent" and len(_payloads(w, BOB)) == 1


def test_r8_a_second_flip_sends_no_old_card(w, monkeypatch) -> None:
    """Three days with no pass, then the cards of those days are old."""
    _pass(w)
    _mention(w, w.task_b, monkeypatch)
    assert _pass(w, at=AT + timedelta(days=3)) == "baseline"
    assert _states(w) == [("skipped", "baseline")]
    _mention(w, _more(w, "Second deal", 9150), monkeypatch)
    assert _pass(w, at=AT + timedelta(days=4)) == "sent"


def test_r8_a_row_that_no_pass_reads_ends_after_a_day(w, monkeypatch) -> None:
    _waiting_card(w, monkeypatch)
    _sql(w, "UPDATE reach_outbox SET created_at = now() - interval '25 hours' "
            "WHERE state = 'planned'")
    _in_org(w, w.p.org_b, lambda: outbox.expire_cards(w.p.org_b))
    assert _states(w) == [("skipped", "expired")]


def test_r8_a_joined_item_goes_after_two_failed_sends(w, monkeypatch) -> None:
    """One push joined two cards, and its send failed. The first card closes. The
    second one still goes."""
    from gateway.push import sender

    _waiting_card(w, monkeypatch)
    _mention(w, _more(w, "Second deal", 9160), monkeypatch)
    real = sender.send_to_member

    async def broken(*a: Any, **k: Any) -> Any:
        raise ConnectionError

    monkeypatch.setattr(sender, "send_to_member", broken)
    assert _pass(w).startswith("error")
    _sql(w, "UPDATE pm_notifications SET read_at = now() WHERE task_id = CAST(:t AS uuid)",
         t=w.task_b)
    assert _pass(w) == "error"
    monkeypatch.setattr(sender, "send_to_member", real)
    assert _pass(w) == "sent"
    [got] = _payloads(w, ALICE)
    assert got["title"].endswith("Second deal")


def test_the_docstring_names_real_tests() -> None:
    """Each mutation of the docstring names a test of this file."""
    named = re.findall(r"``(test_r8_\w+)``", __doc__ or "")
    assert named and all(n in globals() for n in named)
