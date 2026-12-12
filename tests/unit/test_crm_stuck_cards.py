"""CRM-M7 items 2 and 3 (task 6194): stuck deals ask for action.

My open deals past the limit of their stage give one row for the bell and
Needs you, "N deals wait too long", with the next step: open the oldest one.
The row is the kind ``deals_waiting`` of the ``crm`` source, so it stays dark
until ``crm`` is in ``MY_DAY_PROVIDERS`` (an owner act). A Mirror org gets
nothing, because the stage clock of a Mirror org is not known. The real SQL
and the p95 of the provider are in ``test_feed_crm_kinds_r8.py``.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from gateway.reach import classes as reach_classes
from gateway.retrieval.sources import crm_href
from gateway.routes.shell import feed, feed_rank

from tests.unit.test_feed_crm_kinds import (  # noqa: F401  (fixtures by name)
    CRM_MEMBER,
    ME,
    _bound,
    crm,
    member,
)
from tests.unit.test_shell_feed import fakes  # noqa: F401  (a fixture of crm)

REPO = Path(__file__).resolve().parents[2]


def _deal(did: str, days: int, now) -> dict:
    return {"id": did, "name": f"Deal {did}", "stage": "Proposal",
            "status_changed_at": now - timedelta(days=days), "limit_days": 10}


def _waiting(found) -> list:
    return [s for s in found.signals() if s.kind == "deals_waiting"]


class TestTheRow:
    def test_one_stuck_deal_gives_no_row(self, crm):  # noqa: F811
        crm.quiet[ME] = [_deal("d-1", 12, crm.f.now)]
        found = _bound(lambda: feed._crm(member(*CRM_MEMBER)))
        assert _waiting(found) == []
        assert [s.kind for s in found.signals()] == ["deal_quiet"]

    def test_two_stuck_deals_give_one_row_with_the_next_step(self, crm):  # noqa: F811
        crm.quiet[ME] = [_deal("d-new", 12, crm.f.now), _deal("d-old", 30, crm.f.now)]
        found = _bound(lambda: feed._crm(member(*CRM_MEMBER)))
        (row,) = _waiting(found)
        assert row.title == "2 deals wait too long"
        # The next step opens the oldest deal, through the one link builder.
        assert row.href == crm_href("deal", "d-old")
        assert [(a["id"], a["label"]) for a in row.acts] == [("open-deal", "Open the oldest deal")]
        assert row.facts["count"] == 2 and row.facts["stage_days"] == 30
        # The two deal cards stay, and the row does not replace them.
        assert sorted(s.signal_id for s in found.signals() if s.kind == "deal_quiet") == [
            "crm:deal:d-new", "crm:deal:d-old"]

    def test_a_full_read_says_the_count_is_a_floor(self, crm):  # noqa: F811
        rows = [_deal(f"d-{n}", 11 + n, crm.f.now) for n in range(16)]
        row = feed._waiting_deals_signal(rows, crm.f.now.date(), crm.f.now, more=True)
        assert row.title == "16+ deals wait too long"
        assert row.facts["more"] is True

    def test_the_why_line_is_a_code_template(self):
        why = feed._md3_why("deals_waiting", {"count": 3, "oldest": "Pump", "stage": "Proposal",
                                              "stage_days": 30}, None, None)
        assert why == ("deals_waiting", "3 of your open deals passed the limit of their stage. "
                       "Pump has been in Proposal for 30 days. Set a next step to clear it.")

    def test_a_mirror_org_gets_no_row(self, crm):  # noqa: F811
        crm.mode = "mirror"
        crm.quiet[ME] = [_deal("d-1", 12, crm.f.now), _deal("d-2", 20, crm.f.now)]
        found = _bound(lambda: feed._crm(member(*CRM_MEMBER)))
        assert found.signals() == []


class TestTheKindIsRegistered:
    def test_the_provider_lists_it(self):
        assert "deals_waiting" in feed.CRM_KINDS

    def test_the_rank_is_above_the_cards_that_it_sums(self):
        assert feed_rank.BASE["deals_waiting"] > feed_rank.BASE["deal_quiet"]

    def test_the_reach_class_is_the_brief_and_not_an_interrupt(self):
        assert reach_classes.REACH_CLASS["deals_waiting"] == "brief"

    def test_the_label_is_in_the_client_table(self):
        ts = (REPO / "workbench/control_plane/src/lib/shell/feed.ts").read_text(encoding="utf-8")
        assert 'deals_waiting: "Deals waiting"' in ts

    def test_no_crm_link_is_written_in_the_feed(self):
        src = (REPO / "apps/services/gateway/gateway/routes/shell/feed.py").read_text(
            encoding="utf-8")
        assert "/crm?tab=" not in src
