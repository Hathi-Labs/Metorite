"""WS-58 MD-1a — the order of the My Day feed (``my_day_feed.md`` §7).

``feed_rank.py`` holds the base table, the terms of the score, the old-path
group table of §4.3 and the cut. This file holds each one, so a change to
the order fails here first:

* **The table.** Each base, and the rule that the five needs kinds start
  above every other kind, in the needs feed's own order.
* **Each term.** Urgency, the old-path weight from the ONE server matrix
  (``acb_common.priority``), the affinity formula of LOOP-4a
  (``proactive_loop.md`` §7.2 P1), and fatigue (MD-2a): -8 for each visit of
  the day, to -24.
* **One reader of the card counts** (``proactive_loop.md`` §7.1 rule 5,
  §11.1): one module groups ``my_day_card_state`` by kind.
* **The group table** of §4.3, row by row.
* **Rule 1** (the group comes first) and **rule 3** (15 cards for each app,
  and an approval yields).
* **A fixed seed** whose order may change only with the table, and with the
  new-before-seen rule of MD-2a (``my_day_feed.md`` §6.8 item 6).

Rule 2 (a ``drop`` answer never hides a needs card) has no subject until
MD-6a builds ``decide``. Rule 4 (the order holds while the member reads) is
the client's, in MD-1b. Neither is tested here, on purpose.
"""

from __future__ import annotations

import ast
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from acb_common.priority import CELL_META, priority_rank
from gateway.routes.shell import feed, feed_rank
from gateway.routes.shell.needs import KIND_ORDER, PER_APP, Signal, link, tap

#: A fixed instant: Tuesday 13 October 2026, 10:00 UTC.
NOW = datetime(2026, 10, 13, 10, 0, tzinfo=UTC)
TODAY = NOW.date()


class TestTheTable:
    def test_the_base_of_each_kind(self):
        # MD-1, and the eleven MD-3 kinds of §5.9 item 2 (MD-3c).
        assert feed_rank.BASE == {
            # WS-66 RM-2b: the five needs bases rose by 3, to make room for the
            # three reminder kinds above `agent_asks`.
            # AO-2: the AI vendor alert, above `overdue` as in KIND_ORDER.
            "provider_alert": 66,
            # WS-STU I8b-1b: the connection ask, between `approval` and
            # `due_today` as in KIND_ORDER.
            "connection_ask": 57,
            # STU-E9c-1: a timer that ends soon, between `overdue` and
            # `approval` as in KIND_ORDER.
            "timer_soon": 61,
            # WS-STU I10a-2b: a broken connection, between `connection_ask`
            # and `due_today` as in KIND_ORDER.
            "connection_broken": 56,
            # LCJ-5: a connection that needs an admin, right after
            # `connection_broken` as in KIND_ORDER. It ties at 56.
            "connection_attention": 56,
            # CSY-12: a server that stopped answering, after
            # `connection_attention` as in KIND_ORDER. It ties at 56.
            "server_down": 56,
            "overdue": 63, "approval": 59, "due_today": 55, "notification": 51,
            # CRM-FORMS S8: a form record, between `notification` and
            # `needs_reply` as in KIND_ORDER.
            "form_record": 49,
            # WN-6: an invite to link WhatsApp, between `form_record` and
            # `needs_reply` as in KIND_ORDER.
            "whatsapp_invite": 48,
            "needs_reply": 47, "agent_asks": 43, "agent_ask_expired": 41, "decision": 43,
            "agent_questions": 43, "promise_due": 42,
            # IDLE-6d: the idle work of the machines, below `agent_questions`.
            "idle_work": 42,
            "record_late": 42,
            # WN-5: a mail that I must know about, below `needs_reply`.
            "email_notify": 42,
            "crm_followup_due": 41, "block_overlap": 40, "absent_on_due": 39,
            "unblocked": 38, "waiting_quiet": 37, "block_soon": 36, "no_answer": 35,
            "deal_close_passed": 34, "deal_quiet": 33, "day_overbooked": 32,
            "stale_next": 30, "no_plan_yet": 28, "colleague_out": 26,
            # PW-1: the offer "Draft follow-ups for me", a suggestion.
            "followup_offer": 25,
            # WS-53 CRM-Q28 item 14.
            "digest_ready": 24,
            # ORG-USAGE-4a: the weekly usage totals for an admin, below the digest.
            "usage_week": 23,
            # WS-53 CRM-Q32-4: the open questions, below the digest.
            "crm_open_questions": 22,
            # CRM-M7 item 3: the one row "N deals wait too long".
            "deals_waiting": 34,
            # WS-61 KB-9a: a Knowledge gap, below every other kind.
            "kb_gap": 20,
            # WS-61 KB-9b: the review above the gap, the new page below it.
            "doc_needs_review": 21, "doc_shared_with_me": 19,
            # WS-61 KB-9b slice 2: a source stopped syncing.
            "source_sync_failed": 31,
            # WS-66 RM-2b: the member's own reminders, needs kinds below the five.
            "reminder_due": 46, "reminder_check": 45, "reminder_unconfirmed": 44,
        }

    def test_the_reminders_sit_between_agent_asks_and_the_lowest_needs_base(self):
        """WS-66 RM-2b. Mutation: set `reminder_due` to 42, or `needs_reply`
        to 45, and this line fails."""
        reminders = [feed_rank.BASE[k] for k in ("reminder_due", "reminder_check",
                                                 "reminder_unconfirmed")]
        lowest_other_needs = min(feed_rank.BASE[k] for k in KIND_ORDER
                                 if not k.startswith("reminder_"))
        assert reminders == sorted(reminders, reverse=True)
        assert feed_rank.BASE["agent_asks"] < min(reminders)
        assert max(reminders) < lowest_other_needs
        assert feed_rank.BASE["needs_reply"] == lowest_other_needs

    def test_the_needs_kinds_start_above_every_other_kind(self):
        needs = [feed_rank.BASE[k] for k in KIND_ORDER]
        others = [v for k, v in feed_rank.BASE.items() if k not in KIND_ORDER]
        assert min(needs) > max(others)

    def test_the_needs_kinds_keep_the_needs_feeds_own_order(self):
        """RX-7: the needs list puts the two fired reminder kinds FIRST, so
        the bell's cut cannot drop them. The My Day rank keeps them below the
        five others (the test above), so they are the one named exception.
        Mutation: move `needs_reply` ahead of `overdue` in `KIND_ORDER`, and
        this fails."""
        def kept(kinds):
            return [k for k in kinds if k not in ("reminder_due", "reminder_check")]

        by_base = sorted(KIND_ORDER, key=lambda k: -feed_rank.BASE[k])
        assert kept(by_base) == kept(sorted(KIND_ORDER, key=KIND_ORDER.__getitem__))
        first = sorted(KIND_ORDER, key=KIND_ORDER.__getitem__)[:2]
        assert first == ["reminder_due", "reminder_check"]

    def test_an_unknown_kind_raises(self):
        # An MD-9 kind, which no slice has added yet.
        with pytest.raises(KeyError):
            feed_rank.base("lead_replied")
        with pytest.raises(KeyError):
            feed_rank.group("lead_replied", {}, NOW, TODAY)

    def test_the_groups_and_their_order(self):
        assert feed_rank.GROUPS == ("now", "needs_you", "ready", "fyi", "later", "handled")


class TestUrgency:
    @pytest.mark.parametrize(("offset", "points"), [
        (None, 0),
        (timedelta(hours=3), 0),
        (timedelta(hours=2, seconds=1), 0),
        (timedelta(hours=2), 40),
        (timedelta(minutes=20), 40),
        (timedelta(0), 60),
        (-timedelta(days=1), 60),
    ])
    def test_it_grows_as_urgent_at_comes_near(self, offset, points):
        at = None if offset is None else (NOW + offset).isoformat()
        assert feed_rank.urgency("due_today", {}, at, NOW) == points

    @pytest.mark.parametrize(("late", "points"), [(0, 60), (1, 62), (3, 66), (10, 80), (40, 80)])
    def test_an_overdue_task_adds_2_a_day_to_20(self, late, points):
        at = (NOW - timedelta(days=late, hours=1)).isoformat()
        assert feed_rank.urgency("overdue", {"days_late": late}, at, NOW) == points

    def test_days_late_counts_only_for_overdue(self):
        assert feed_rank.urgency("due_today", {"days_late": 5}, None, NOW) == 0


class TestWeight:
    def test_the_level_of_each_cell_comes_from_its_d78_rank(self):
        assert set(feed_rank.LEVEL_BY_CELL) == set(CELL_META)
        for cell, level in feed_rank.LEVEL_BY_CELL.items():
            assert level == round((7 - CELL_META[cell][0]) * 4 / 6), cell
            assert 0 <= level <= 4

    def test_a_higher_rank_never_weighs_less(self):
        cells = sorted(CELL_META, key=lambda c: CELL_META[c][0])
        levels = [feed_rank.LEVEL_BY_CELL[c] for c in cells]
        assert levels == sorted(levels, reverse=True)
        assert levels[0] == 4 and levels[-1] == 0

    @pytest.mark.parametrize("cell", sorted(CELL_META))
    def test_the_weight_is_the_level_times_6(self, cell):
        assert feed_rank.weight({"priority": cell}) == feed_rank.LEVEL_BY_CELL[cell] * 6

    def test_no_level_weighs_nothing(self):
        assert feed_rank.weight({}) == 0
        assert feed_rank.weight({"priority": None}) == 0
        assert feed_rank.weight({"priority": "HIGH"}) == 0

    def test_the_level_is_the_one_servers_matrix(self):
        # The provider stores `task_cell`; its rank is `priority_rank`.
        due = (NOW + timedelta(hours=1)).isoformat()
        rank = priority_rank(important=True, leveraged=True, due_at=due, now=NOW)
        assert rank == CELL_META["critical"][0]
        assert feed_rank.weight({"priority": "critical"}) == 24


class TestTheApprovalWeight:
    """APR-3 (``email_app_master_plan.md`` §26.4 item 4, §26.7 APR-3 item 3):
    6 more for a Needs Reply thread with the approval mark, beside the
    promise term and outside ``feed_decide.old_level``."""

    def test_it_is_6_and_sits_between_a_notification_and_a_task_due_today(self):
        assert feed_rank.APPROVAL_WEIGHT == 6
        marked = feed_rank.BASE["needs_reply"] + feed_rank.APPROVAL_WEIGHT
        assert marked == 53
        assert feed_rank.BASE["notification"] < marked < feed_rank.BASE["due_today"]

    def test_only_a_marked_needs_reply_card_gets_it(self):
        assert feed_rank.weight({"approval_ask": True}, ["needs_reply"]) == 6
        assert feed_rank.weight({"approval_ask": False}, ["needs_reply"]) == 0
        assert feed_rank.weight({}, ["needs_reply"]) == 0
        # A truthy value that is not True is no mark.
        assert feed_rank.weight({"approval_ask": "true"}, ["needs_reply"]) == 0
        # The mark of a card that holds no needs_reply signal is no mark.
        assert feed_rank.weight({"approval_ask": True}, ["promise_due"]) == 10
        # Beside the promise term: both add.
        assert feed_rank.weight({"approval_ask": True}, ["needs_reply", "promise_due"]) == 16
        assert feed_rank.weight({"approval_ask": True}, iter(["needs_reply"])) == 6

    def test_the_old_level_holds_no_mark(self):
        from gateway.routes.shell import feed_decide

        assert feed_rank.weight({"approval_ask": True}) == 0
        assert feed_decide.old_level({"facts": {"approval_ask": True}}) == 0

    def test_of_two_new_cards_of_the_same_age_the_marked_one_comes_first(self):
        at = NOW - timedelta(hours=3)

        def thread(sid: str, mark: bool | None) -> Signal:
            facts = {"who": "Dana", "waiting_since": at.isoformat(), "account": "a",
                     "message_id": "m"}
            if mark is not None:
                facts["approval_ask"] = mark
            return Signal(signal_id=f"email:a:{sid}", app="email", kind="needs_reply",
                          entity={"type": "thread", "id": sid, "label": sid}, title=sid,
                          facts=facts, href="/email", at=at.isoformat(),
                          acts=(link("open-thread", "Open thread", "/email"),))

        # The id would put `aa` first. Only the mark moves `zz` ahead of it.
        cards = feed.build_cards([thread("aa", False), thread("zz", True)],
                                 NOW, ZoneInfo("UTC"), TODAY)
        got = [(c["signal_id"], c["group"], c["score"]) for c in feed_rank.order(cards, 10)]
        assert got == [("email:a:zz", "needs_you", 47 + 6), ("email:a:aa", "needs_you", 47)]
        # Non-vacuity: with no mark the id decides, and `aa` is first.
        plain = feed.build_cards([thread("aa", None), thread("zz", None)],
                                 NOW, ZoneInfo("UTC"), TODAY)
        assert [c["signal_id"] for c in feed_rank.order(plain, 10)] == [
            "email:a:aa", "email:a:zz"]


class TestTheAffinityFormula:
    """LOOP-4a, ``proactive_loop.md`` §7.2 P1: ``trunc((acted - not_useful)
    / shown * 20)``, held between -20 and +20, and 0 below 5 shown.

    Mutations, each killed here: a floor in place of the truncation (7, 0, 1
    gives -3), a round (7, 1, 0 gives 3), no clamp (5, 9, 0 gives 36), the
    floor of 5 moved to 3 (3, 0, 3 gives -20), a count that reads a string or
    a float, and the term of before, always 0."""

    @pytest.mark.parametrize(("shown", "acted", "not_useful", "term"), [
        (5, 0, 3, -12),    # the pin: five shown, three "Not useful"
        (3, 0, 3, 0),      # the pin: fewer than 5 shown gives 0
        (4, 4, 0, 0),
        (0, 0, 0, 0),
        (5, 5, 0, 20),
        (5, 0, 5, -20),
        (7, 0, 1, -2),     # -2.857 truncates toward 0
        (7, 1, 0, 2),      # 2.857 truncates toward 0
        (10, 3, 1, 4),
        (10, 1, 1, 0),
        (5, 9, 0, 20),     # held at +20
        (5, 0, 9, -20),    # held at -20
    ])
    def test_the_table(self, shown, acted, not_useful, term):
        counts = {"shown": shown, "acted": acted, "not_useful": not_useful}
        assert feed_rank.affinity(counts) == term

    @pytest.mark.parametrize("counts", [None, {}, {"shown": "9", "not_useful": 9},
                                        {"shown": 9.0, "not_useful": 9},
                                        {"shown": 9, "not_useful": "9"},
                                        {"shown": 9, "not_useful": True}])
    def test_no_counts_or_bad_counts_give_0(self, counts):
        assert feed_rank.affinity(counts) == 0

    def test_the_score_holds_no_affinity_term(self):
        # The state join adds the member's term (`state.join`). The score of
        # a card with no state stays base + urgency + weight.
        assert feed_rank.score("stale_next", {}, None, NOW) == feed_rank.BASE["stale_next"]


#: The repository root, and the code roots that the scan reads.
REPO = Path(__file__).resolve().parents[2]
SCAN_ROOTS = ("apps", "packages")
#: The one module that may group ``my_day_card_state`` by kind.
COUNT_READER = "apps/services/gateway/gateway/routes/shell/feed_decide.py"
_GROUP_BY_KIND = re.compile(r"\bgroup\s+by\s+(?:[\w.]+\s*,\s*)*(?:\w+\.)?kind\b",
                            re.IGNORECASE)


def _strings(source: str) -> list[str]:
    """Each string literal of a module, with each f-string joined over its
    constant parts. Adjacent literals are one node already."""
    out: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
        elif isinstance(node, ast.JoinedStr):
            out.append("".join(v.value for v in node.values
                               if isinstance(v, ast.Constant) and isinstance(v.value, str)))
    return out


def count_readers(root: Path) -> list[str]:
    """The modules under *root* with a SQL text that names
    ``my_day_card_state`` and groups by ``kind``."""
    hits: set[str] = set()
    for top in SCAN_ROOTS:
        for path in (root / top).rglob("*.py"):
            if any(part in ("node_modules", ".venv", "tests") for part in path.parts):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "my_day_card_state" not in text:
                continue
            if any("my_day_card_state" in s and _GROUP_BY_KIND.search(s)
                   for s in _strings(text)):
                hits.add(path.relative_to(root).as_posix())
    return sorted(hits)


class TestOneReaderOfTheCounts:
    """LOOP-4a, ``proactive_loop.md`` §7.1 rule 5 and §11.1: one read counts
    the cards of a kind, ``feed_decide._habits``. The learned affinity and the
    shadow state both read it.

    Mutation: add a second SQL text that groups ``my_day_card_state`` by kind
    to any module under ``apps/`` or ``packages/``. ``test_one_module`` then
    names it and fails. ``test_the_scan_can_fail`` plants one to prove it."""

    def test_one_module_groups_the_card_state_by_kind(self):
        assert count_readers(REPO) == [COUNT_READER]

    def test_the_one_reader_is_the_habits_read(self):
        from gateway.routes.shell import feed_decide

        assert "my_day_card_state" in feed_decide._HABITS_SQL
        assert _GROUP_BY_KIND.search(feed_decide._HABITS_SQL)

    def test_the_scan_can_fail(self, tmp_path):
        planted = tmp_path / "apps" / "svc" / "second.py"
        planted.parent.mkdir(parents=True)
        planted.write_text(
            '_SQL = (\n    "SELECT s.kind, count(*) FROM my_day_card_state s "\n'
            '    f"WHERE organization_id = {ORG} GROUP BY state, s.kind"\n)\n',
            encoding="utf-8")
        quiet = tmp_path / "packages" / "lib" / "other.py"
        quiet.parent.mkdir(parents=True)
        quiet.write_text('_SQL = "SELECT count(*) FROM my_day_card_state GROUP BY mode"\n',
                         encoding="utf-8")
        assert count_readers(tmp_path) == ["apps/svc/second.py"]


class TestTheOtherTerms:
    @pytest.mark.parametrize(("visits", "points"),
                             [(0, 0), (1, 8), (2, 16), (3, 24), (4, 24), (9, 24), (-1, 0)])
    def test_fatigue_is_8_for_each_visit_to_24(self, visits, points):
        # MD-2a, §7: "-8 for each visit with no act, to -24 at most".
        assert feed_rank.fatigue(visits) == points

    def test_the_score_is_the_sum(self):
        facts = {"priority": "important", "days_late": 2}
        at = (NOW - timedelta(days=2)).isoformat()
        assert feed_rank.score("overdue", facts, at, NOW) == 63 + (60 + 4) + 12


class TestTheGroupTable:
    @pytest.mark.parametrize(("kind", "facts", "group"), [
        ("overdue", {}, "needs_you"),
        # RX-5: a due date is a day, so no hour moves a task into Now.
        ("due_today", {"due_at": (NOW + timedelta(minutes=90)).isoformat()}, "needs_you"),
        ("due_today", {"due_at": (NOW + timedelta(hours=5)).isoformat()}, "needs_you"),
        ("notification", {"notification": "assigned"}, "needs_you"),
        ("notification", {"notification": "mention"}, "needs_you"),
        ("notification", {"notification": "nudge"}, "needs_you"),
        ("notification", {"notification": "comment"}, "fyi"),
        ("approval", {}, "needs_you"),
        ("needs_reply", {}, "needs_you"),
        ("block_soon", {}, "now"),
        ("block_overlap", {"overlap_day": TODAY.isoformat()}, "now"),
        ("block_overlap", {"overlap_day": (TODAY + timedelta(days=2)).isoformat()}, "needs_you"),
        ("day_overbooked", {"day": TODAY.isoformat()}, "needs_you"),
        ("day_overbooked", {"day": (TODAY + timedelta(days=1)).isoformat()}, "fyi"),
        ("no_plan_yet", {}, "needs_you"),
        # The MD-3 rows (§5.9 item 3, MD-3c).
        ("unblocked", {}, "ready"),
        ("waiting_quiet", {}, "needs_you"),
        ("stale_next", {}, "fyi"),
        ("absent_on_due", {}, "needs_you"),
        ("promise_due", {"due_at": (NOW + timedelta(minutes=90)).isoformat()}, "now"),
        ("promise_due", {"due_at": NOW.isoformat()}, "now"),
        ("promise_due", {"due_at": (NOW + timedelta(hours=3)).isoformat()}, "needs_you"),
        ("promise_due", {"due_at": (NOW - timedelta(minutes=1)).isoformat()}, "needs_you"),
        ("promise_due", {}, "needs_you"),
        ("no_answer", {}, "needs_you"),
        ("crm_followup_due", {"due_at": (NOW + timedelta(hours=2)).isoformat()}, "now"),
        ("crm_followup_due", {"due_at": (NOW + timedelta(hours=2, seconds=1)).isoformat()},
         "needs_you"),
        ("crm_followup_due", {"due_at": (NOW - timedelta(days=1)).isoformat()}, "needs_you"),
        ("deal_quiet", {}, "fyi"),
        ("deal_close_passed", {}, "needs_you"),
        ("colleague_out", {}, "fyi"),
        ("agent_asks", {}, "needs_you"),
        ("agent_ask_expired", {}, "needs_you"),
        ("decision", {}, "needs_you"),
        ("agent_questions", {}, "needs_you"),
        ("digest_ready", {}, "fyi"),
        # WS-53 CRM-Q32-4: needs you while a question about money is open.
        ("crm_open_questions", {"money": True}, "needs_you"),
        ("crm_open_questions", {"money": False}, "fyi"),
        ("crm_open_questions", {}, "fyi"),
        # WS-61 KB-9a: a Knowledge gap is a thing to know.
        ("kb_gap", {"askers": 3}, "fyi"),
        ("doc_needs_review", {}, "fyi"),
        ("doc_shared_with_me", {}, "fyi"),
        # WS-66 RM-2: a fired reminder is now. A check-back and a give-up ask.
        ("reminder_due", {}, "now"),
        ("reminder_check", {"cycles": 1}, "needs_you"),
        ("reminder_unconfirmed", {}, "needs_you"),
    ])
    def test_each_row_of_section_4_3(self, kind, facts, group):
        assert feed_rank.group(kind, facts, NOW, TODAY) == group


def _card(sid: str, *, group: str, score: int, app: str = "tasks", kind: str = "overdue",
          at: datetime | None = None) -> dict:
    return {"signal_id": sid, "group": group, "score": score, "app": app, "kind": kind,
            "at": at.isoformat() if at else None}


class TestTheMostUrgentGroup:
    @pytest.mark.parametrize(("groups", "best"), [
        (["fyi", "now"], "now"),
        (["needs_you", "fyi"], "needs_you"),
        (["fyi", "ready", "needs_you"], "needs_you"),
        (["ready", "fyi"], "ready"),
        (["fyi"], "fyi"),
    ])
    def test_the_order_is_now_needs_you_ready_fyi(self, groups, best):
        assert feed_rank.most_urgent(groups) == best


class TestRuleOneTheGroupComesFirst:
    def test_a_low_score_in_now_comes_before_a_high_score_in_needs_you(self):
        cards = [_card("a", group="needs_you", score=200), _card("b", group="now", score=1),
                 _card("c", group="fyi", score=500)]
        assert [c["signal_id"] for c in feed_rank.order(cards, 10)] == ["b", "a", "c"]

    def test_inside_a_group_the_higher_score_then_the_older_time(self):
        cards = [_card("late", group="now", score=50, at=NOW),
                 _card("early", group="now", score=50, at=NOW - timedelta(hours=1)),
                 _card("best", group="now", score=90, at=NOW + timedelta(hours=1)),
                 _card("none", group="now", score=50)]
        assert [c["signal_id"] for c in feed_rank.order(cards, 10)] == [
            "best", "early", "late", "none"]


class TestRuleThreeTheCapsStay:
    def test_one_app_gives_15_cards_at_most_its_best(self):
        cards = [_card(f"t{i:02d}", group="needs_you", score=i) for i in range(20)]
        cards.append(_card("e", group="needs_you", score=0, app="email", kind="needs_reply"))
        got = feed_rank.order(cards, 80)
        tasks = [c["signal_id"] for c in got if c["app"] == "tasks"]
        assert len(tasks) == PER_APP
        assert tasks[-1] == "t05"  # the five lowest scores are out
        assert "e" in [c["signal_id"] for c in got]

    def test_an_approval_takes_only_the_room_left(self):
        own = [_card(f"o{i}", group="needs_you", score=10) for i in range(5)]
        asks = [_card(f"a{i}", group="needs_you", score=99, app="approvals", kind="approval")
                for i in range(3)]
        full = feed_rank.order(own + asks, 5)
        assert [c["signal_id"] for c in full] == ["o0", "o1", "o2", "o3", "o4"]
        room = feed_rank.order(own[:3] + asks, 5)
        assert [c["kind"] for c in room].count("approval") == 2
        # Inside the limit, the order is still the score's.
        assert [c["signal_id"] for c in room][:2] == ["a0", "a1"]


# ── The fixed seed ───────────────────────────────────────────────────────────


def _signal(sid: str, kind: str, app: str, *, facts: dict, at: datetime | None = None,
            urgent: datetime | None = None, title: str = "A task") -> Signal:
    task_id = sid.split(":", 1)[1]
    return Signal(
        signal_id=sid, app=app, kind=kind,
        entity={"type": "task", "id": task_id, "label": title}, title=title,
        facts=facts, href=f"/projects?task={task_id}",
        acts=(tap("done", "Done", "done", task_id),) if app == "tasks"
        else (link("open", "Open", "/calendar"),),
        at=at.isoformat() if at else None, urgent_at=urgent.isoformat() if urgent else None,
    )


def _seed() -> list[Signal]:
    hour = timedelta(hours=1)
    return [
        _signal("tasks:old", "overdue", "tasks", at=NOW - 72 * hour, urgent=NOW - 72 * hour,
                facts={"due_at": (NOW - 72 * hour).isoformat(), "days_late": 3,
                       "priority": "low-priority"}),
        _signal("tasks:crit", "overdue", "tasks", at=NOW - 2 * hour, urgent=NOW - 2 * hour,
                facts={"due_at": (NOW - 2 * hour).isoformat(), "days_late": 0,
                       "priority": "critical"}),
        _signal("tasks:soon", "due_today", "tasks", at=NOW + hour,
                facts={"due_at": (NOW + hour).isoformat(), "priority": "important"}),
        _signal("tasks:eve", "due_today", "tasks", at=NOW + 8 * hour,
                facts={"due_at": (NOW + 8 * hour).isoformat(), "priority": "urgent"}),
        _signal("tasks:blk", "block_soon", "calendar", at=NOW + 0.25 * hour,
                urgent=NOW + 0.25 * hour,
                facts={"block_start": (NOW + 0.25 * hour).isoformat(), "minutes": 15}),
        _signal("tasks:note", "notification", "projects", at=NOW - hour,
                facts={"notification": "comment", "who": "ravi", "at": (NOW - hour).isoformat()}),
        _signal("tasks:ask", "notification", "projects", at=NOW - 3 * hour,
                facts={"notification": "assigned", "who": "priya",
                       "at": (NOW - 3 * hour).isoformat()}),
        _signal("tasks:wk", "block_overlap", "calendar", at=NOW + 50 * hour,
                urgent=NOW + 50 * hour,
                facts={"overlaps": ["B"], "overlap_ids": ["b"],
                       "overlap_at": (NOW + 50 * hour).isoformat(),
                       "overlap_day": (TODAY + timedelta(days=2)).isoformat()}),
    ]


class TestTheFixedSeed:
    def test_the_order_of_the_seed(self):
        # ⚠️ This order changes ONLY when the table changes. A change here
        # with no change to BASE, the terms or the group table is a defect.
        cards = feed.build_cards(_seed(), NOW, ZoneInfo("UTC"), TODAY)
        got = [(c["signal_id"], c["group"], c["score"]) for c in feed_rank.order(cards, 40)]
        assert got == [
            ("tasks:blk", "now", 36 + 40),
            ("tasks:crit", "needs_you", 63 + 60 + 24),
            ("tasks:old", "needs_you", 63 + 66 + 0),
            ("tasks:eve", "needs_you", 55 + 0 + 18),
            ("tasks:soon", "needs_you", 55 + 0 + 12),
            ("tasks:ask", "needs_you", 51),
            ("tasks:wk", "needs_you", 40),
            ("tasks:note", "fyi", 51),
        ]

    def test_a_seen_card_moves_only_behind_the_new_cards_of_its_group(self):
        # MD-2a, §6.8 item 6: inside a group a new card sorts before a seen
        # one. That rule alone changes the seed: `tasks:crit` drops behind the
        # new cards of Needs you, and nothing else moves.
        cards = feed.build_cards(_seed(), NOW, ZoneInfo("UTC"), TODAY)
        for c in cards:
            c["state"] = "seen" if c["signal_id"] == "tasks:crit" else "new"
        got = [c["signal_id"] for c in feed_rank.order(cards, 40)]
        assert got == ["tasks:blk", "tasks:old", "tasks:eve", "tasks:soon", "tasks:ask",
                       "tasks:wk", "tasks:crit", "tasks:note"]
