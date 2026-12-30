"""WS-STU BRAIN-11: the My Day card of a late Studio record (``record_late``).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-11.md``. Hermetic. The store is a
fake here, so these cases hold the source, its gates, the words of the card, the
places that a kind must be in, and what a fault does. The rules of the store run
on a real database in ``test_feed_studio_late_r8.py``.
"""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import json
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("gateway.routes.shell", reason="gateway not installed")

from acb_common import get_settings
from acb_common.studio_fields import FieldSpec
from gateway.reach import classes, plan
from gateway.routes.shell import cache, feed, feed_decide, feed_rank, needs, state
from gateway.routes.shell import prefs as shell_prefs
from gateway.routes.studio import invoke
from gateway.studio import late_records, objects_store
from gateway.studio.late_records import LateCard, LateFound

from tests.unit import test_shell_feed as feed_base
from tests.unit.test_shell_feed import (  # noqa: F401
    FULL,
    ORG,
    fakes,
    golden_answers,
    member,
    run_feed,
    run_needs,
    with_source_apps,
)

_REPO = Path(__file__).resolve().parents[2]
UTC_ZONE = ZoneInfo("UTC")
NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
RID = "11111111-1111-1111-1111-111111111111"
FIRM = "22222222-2222-2222-2222-222222222222"


def _late(due: datetime, *, rid: str = RID, linked: str | None = None,
          title: str = "Claim 42") -> LateCard:
    return LateCard("p-1", "claim", rid, title, due.isoformat(), linked)


def _card(due: datetime, *, now: datetime = NOW, tz: ZoneInfo = UTC_ZONE,
          linked: str | None = None) -> dict[str, Any]:
    signal = feed._record_late_signal(_late(due, linked=linked))
    return feed.build_cards([signal], now, tz, now.astimezone(tz).date())[0]


def _studio_member(*features: str):
    """A member of the org, with the Studio when *features* is empty."""
    return dataclasses.replace(member(*(features or (*FULL, "studio"))), organization_id=ORG)


@pytest.fixture
def listed(monkeypatch):
    """``studio_late`` on the provider list, STUDIO_ORGS on, and a fake store."""
    w = SimpleNamespace(cards=(), capped=False, raises=None, users=[])

    async def late_cards(user: Any) -> LateFound:
        w.users.append(user)
        if w.raises is not None:
            raise w.raises
        return LateFound(tuple(w.cards), w.capped)

    monkeypatch.setattr(late_records, "late_cards", late_cards)
    monkeypatch.setattr(get_settings(), "my_day_providers", "studio_late")
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    return w


# ── The source and its places ───────────────────────────────────────────────

def test_the_source_is_feed_only_gated_and_belongs_to_the_studio(monkeypatch) -> None:
    p = needs.REGISTRY["studio_late"]
    assert (p.needs, p.gated, p.features, p.app) == (False, True, ("studio",), "studio")
    assert p.kinds == frozenset({"record_late"}) and p not in needs.needs_providers()
    monkeypatch.setattr(get_settings(), "my_day_providers", "")
    assert p not in needs.feed_only_providers()
    monkeypatch.setattr(get_settings(), "my_day_providers", "studio_late")
    assert p in needs.feed_only_providers()
    assert needs.source_app("studio_late") == "studio"
    assert "record_late" not in needs.KIND_ORDER


def test_the_kind_is_in_each_place_a_feed_kind_must_be() -> None:
    assert feed_rank.BASE["record_late"] == 42
    assert feed_rank.group("record_late", {}, NOW, NOW.date()) == "needs_you"
    # MAX_KINDS is the count of the kinds, so a member can mute each one.
    assert "record_late" in shell_prefs.feed_kinds()
    # 44 since SGN-4e added `member_joined`.
    assert shell_prefs.MAX_KINDS == 44 == len(shell_prefs.feed_kinds())
    ops = (_REPO / "deploy/gcp/ops_logs.py").read_text(encoding="utf-8")
    listed = re.search(r"FEED_SOURCES = .*?\{(.*?)\}", ops, re.S)
    assert listed is not None and '"studio_late"' in listed[1]
    label = (_REPO / "workbench/control_plane/src/lib/shell/feed.ts").read_text(encoding="utf-8")
    assert 'record_late: "Late"' in label
    spec = (_REPO / "project-docs/specs/my_day_feed.md").read_text(encoding="utf-8")
    assert "| `record_late` | Needs you |" in spec


def test_a_member_can_mute_the_kind() -> None:
    """The write path of the preferences takes the kind, with each other kind."""
    every = sorted(shell_prefs.feed_kinds())
    assert shell_prefs._CLEAN["mutes"](every) == every and "record_late" in every


def test_the_card_reaches_no_channel_outside_the_app() -> None:
    assert classes.REACH_CLASS["record_late"] == "none"
    assert classes.reach_class({"kind": "record_late"}, frozenset()) == "none"
    late = {**_card(NOW - timedelta(days=2)), "folded": []}
    other = {**late, "signal_id": "tasks:1", "kind": "approval"}
    assert plan.on_whatsapp([late, other]) == [other]
    assert plan.interrupt_candidates([late], set(), NOW) == []


def test_the_why_key_has_the_short_life() -> None:
    """No event says that a record closed, so the cached answer lives 60 s."""
    card = _card(NOW - timedelta(days=5))
    assert card["why_key"] == "record_late" and card["why_key"] in cache.COUNTDOWN_WHY_KEYS


# ── 1 and 15: the words ─────────────────────────────────────────────────────

@pytest.mark.parametrize(("due", "why"), [
    (NOW - timedelta(days=5), "5 days late.{} Due on 20 Dec."),
    (NOW - timedelta(days=1), "1 day late.{} Due on 24 Dec."),
    (NOW - timedelta(hours=3), "Late since 07:00 today.{}"),
])
def test_the_line_starts_with_the_days_then_the_name_then_the_date(due, why) -> None:
    """A phone shows about 30 characters of the line."""
    card = _card(due)
    assert card["why"] == why.format("") and card["group"] == "needs_you" and card["app"] == "studio"
    assert _card(due, linked="Acme Ltd.")["why"] == why.format(" For Acme Ltd.")
    assert card["facts"] == {"due_at": due.isoformat(), "linked": None}
    assert card["score"] == 42
    [act] = card["acts"]
    assert (act["way"], act["href"]) == ("open", needs.timer_href("p-1", "claim", RID))


def test_two_members_read_the_days_of_their_own_local_dates() -> None:
    """23 December 20:00 UTC is 24 December in Kolkata, and 23 in New York."""
    due = datetime(2026, 12, 23, 20, 0, tzinfo=UTC)
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    assert _card(due, now=now, tz=ZoneInfo("Asia/Kolkata"))["why"] == "1 day late. Due on 24 Dec."
    assert _card(due, now=now, tz=ZoneInfo("America/New_York"))["why"] == (
        "2 days late. Due on 23 Dec.")


def test_a_long_name_is_cut_and_a_card_with_no_name_says_nothing_of_a_link() -> None:
    card = _card(NOW - timedelta(days=5), linked="N" * 400)
    assert len(card["facts"]["linked"]) <= feed.LINKED_CLIP
    assert "For" not in _card(NOW - timedelta(days=5))["why"]


def test_the_id_takes_a_dismiss_and_a_new_due_time_brings_the_card_back() -> None:
    one = feed._record_late_signal(_late(NOW - timedelta(days=5)))
    two = feed._record_late_signal(_late(NOW - timedelta(days=2)))
    named = feed._record_late_signal(_late(NOW - timedelta(days=5), linked="Acme"))
    assert one.signal_id == two.signal_id == f"studio_late:p-1:claim:{RID}"
    assert re.fullmatch(state.SIGNAL_ID_PATTERN, one.signal_id)
    prints = [state.state_fp(s.signal_id, s.facts) for s in (one, two, named)]
    assert prints[0] == prints[2] != prints[1]


# ── 10 and 11: the gates ────────────────────────────────────────────────────

def test_a_member_without_the_studio_reads_absent(fakes, listed) -> None:  # noqa: F811
    listed.cards = (_late(NOW),)
    answer = run_feed(_studio_member(*FULL))
    assert answer["sources"]["studio_late"] == "absent" and listed.users == []
    assert run_feed(_studio_member())["sources"]["studio_late"] == "ok"
    assert len(listed.users) == 1


@pytest.mark.parametrize("orgs", ["", "org-other"])
def test_an_org_off_the_studio_flag_reads_absent(fakes, listed, monkeypatch, orgs) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "studio_orgs", orgs)
    assert run_feed(_studio_member())["sources"]["studio_late"] == "absent"
    assert listed.users == []


def test_off_the_list_the_answer_is_byte_equal_and_no_read_runs(fakes, listed, monkeypatch) -> None:  # noqa: F811
    listed.cards = (_late(NOW - timedelta(days=5)),)
    monkeypatch.setattr(get_settings(), "studio_timer_bell_orgs", "")
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    monkeypatch.setattr(get_settings(), "my_day_providers", "")
    expected = json.loads(feed_base.GOLDEN.read_text(encoding="utf-8"))
    with monkeypatch.context() as m:
        got = golden_answers(fakes, m)
        assert got == {k: with_source_apps(v) for k, v in expected.items()}
    fakes.slow_calendar = 0.0
    # A member of the Studio, in an org with STUDIO_ORGS on: the bytes of an app
    # that has no such source at all.
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    user = _studio_member()
    off = json.dumps(run_feed(user), default=str)
    assert listed.users == [] and "studio_late" not in off
    with monkeypatch.context() as m:
        m.setattr(needs, "REGISTRY",
                  {k: v for k, v in needs.REGISTRY.items() if k != "studio_late"})
        assert json.dumps(run_feed(user), default=str) == off
    monkeypatch.setattr(get_settings(), "my_day_providers", "studio_late")
    assert json.dumps(run_feed(user), default=str) != off, "control: the list opens the source"


def test_the_bell_is_equal_with_the_source_on_and_off(fakes, listed, monkeypatch) -> None:  # noqa: F811
    listed.cards = (_late(NOW - timedelta(days=5)),)
    on = json.dumps(run_needs(_studio_member()), default=str)
    monkeypatch.setattr(get_settings(), "my_day_providers", "")
    assert json.dumps(run_needs(_studio_member()), default=str) == on
    assert listed.users == [] and "record_late" not in on


# ── 14: a fault ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raises", [
    objects_store.QueryError("query_timeout", "The late records took too long to read."), TimeoutError()])
def test_a_store_fault_reads_failed_and_leaves_the_other_cards(fakes, listed, raises) -> None:  # noqa: F811
    listed.cards = (_late(NOW - timedelta(days=5)),)
    ok = run_feed(_studio_member())
    assert ok["sources"]["studio_late"] == "ok"
    listed.raises = raises
    answer = run_feed(_studio_member())
    assert answer["sources"]["studio_late"] == "failed"
    kept = [c["signal_id"] for c in ok["cards"] if c["kind"] != "record_late"]
    assert [c["signal_id"] for c in answer["cards"]] == kept and kept


def test_the_linked_name_never_goes_to_the_decide_model() -> None:
    """The name of a customer is not a state fact, so no model of the feed reads
    it, and a new name does not change the fingerprint of a card."""
    assert "linked" not in feed_decide.STATE_FACTS and "linked" not in state.STATE_FACTS
    ctx = SimpleNamespace(one_thing=None)
    sent = feed_decide.card_state("c1", _card(NOW - timedelta(days=5), linked="Acme Ltd"), ctx)
    assert sent["facts"]["due_at"] and "Acme" not in json.dumps(sent)


# ── The names, as the member (6 and 14) ─────────────────────────────────────

USER = SimpleNamespace(email="ana@x.test", organization_id=ORG, sandbox=None)


@pytest.fixture
def names(monkeypatch):
    """The open readers of the owning apps, faked. A hit is ``(kind, id, title)``."""
    w = SimpleNamespace(calls=[], hits=[], raises=None, sleep=0.0)

    class _Source:
        async def open_refs(self, user: Any, refs: list[str]) -> list[Any]:
            w.calls.append((user, list(refs)))
            if w.sleep:
                await asyncio.sleep(w.sleep)
            if w.raises is not None:
                raise w.raises
            return [SimpleNamespace(kind=k, id=i, title=t) for k, i, t in w.hits]

    monkeypatch.setattr(invoke, "_core_source", lambda key: _Source())
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "*")
    return w


async def _cards_with(monkeypatch, links: list[tuple[str, str] | None]) -> list[str | None]:
    async def store(org: str, member: str) -> Any:
        assert (org, member) == (ORG, "ana@x.test")
        return [(_late(NOW, rid=str(n)), link) for n, link in enumerate(links)], False

    monkeypatch.setattr(late_records, "_read_store", store)
    return [c.linked for c in (await late_records.late_cards(USER)).cards]


async def test_the_names_are_read_as_the_member_with_one_read_for_all(names, monkeypatch) -> None:
    kind = invoke.CORE_NAME_SOURCES["crm.company"][1]
    # The reader also answers a record that nobody asked for, and it is ignored.
    names.hits = [(kind, FIRM, "Acme Ltd"), (kind, RID, "Not asked")]
    link = ("crm.company", FIRM)
    assert await _cards_with(monkeypatch, [link, None, link]) == ["Acme Ltd", None, "Acme Ltd"]
    [(user, refs)] = names.calls
    assert user is USER and refs == [f"{kind}:{FIRM}"]


@pytest.mark.parametrize("fault", ["refused", "error", "slow"])
async def test_a_fault_of_the_names_keeps_each_card(names, monkeypatch, fault) -> None:
    from fastapi import HTTPException

    if fault == "slow":
        monkeypatch.setattr(late_records, "NAMES_BUDGET_S", 0.02)
        names.sleep = 30.0
    else:
        names.raises = HTTPException(403) if fault == "refused" else RuntimeError("the CRM is down")
    assert await _cards_with(monkeypatch, [("crm.company", FIRM), None]) == [None, None]
    assert len(names.calls) == 1


async def test_the_flag_off_and_a_sandbox_read_no_name(names, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "")
    assert await _cards_with(monkeypatch, [("crm.company", FIRM)]) == [None]
    monkeypatch.setattr(get_settings(), "studio_core_names_orgs", "*")
    boxed = SimpleNamespace(**{**vars(USER), "sandbox": object()})
    assert await late_records._linked_names(boxed, ORG, [("crm.company", FIRM)]) == {}
    assert names.calls == []


def _field(key: str, to: str | None = None, **kw: Any) -> FieldSpec:
    return FieldSpec(key=key, type="relation" if to else "text", to=to, **kw)


def test_the_first_relation_to_one_core_record_gives_the_link() -> None:
    value = {"id": FIRM.upper()}
    fields = [_field("title"), _field("part", "part"), _field("many", "crm.contact", many=True),
              _field("customer", "crm.company"), _field("job", "task")]
    data = {"part": value, "many": [value], "customer": value, "job": {"id": RID}}
    assert late_records._link(fields, data, ["part"]) == ("crm.company", FIRM)
    # A value that the member may not read is not in `data`. The card then names
    # nothing: the next relation does not take its place.
    assert late_records._link(fields, {**data, "customer": None}, ["part"]) is None
    for bad in ("x", {"id": "x"}, {}, [value]):
        assert late_records._link(fields, {**data, "customer": bad}, ["part"]) is None
    # An object of the app with the name `task` is no core task.
    assert late_records._link(fields[-1:], data, ["task"]) is None
    assert late_records._link(fields[-1:], data, []) == ("task", RID)
    # A project and a person give no name in this slice.
    for to in ("project", "person"):
        assert late_records._link([_field("x", to)], {"x": value}, []) is None


# ── The deadline and the shape of the module ────────────────────────────────

async def test_the_whole_store_read_has_one_deadline(monkeypatch) -> None:
    async def slow(org: str, member: str) -> Any:
        await asyncio.sleep(30)

    monkeypatch.setattr(late_records, "_read_store", slow)
    monkeypatch.setattr(late_records, "STORE_BUDGET_S", 0.02)
    monkeypatch.setattr(late_records, "STORE_GRACE_S", 0.02)
    with pytest.raises(TimeoutError):
        await late_records.late_cards(USER)


async def test_the_outer_limit_waits_for_the_end_of_the_statement(monkeypatch) -> None:
    """Postgres ends a slow statement at STORE_BUDGET_S. The outer limit comes later,
    so its error is the clean one, and no cancel breaks the connection."""
    async def ends_at_the_budget(org: str, member: str) -> Any:
        await asyncio.sleep(0.1)
        raise objects_store.QueryError("query_timeout", "too long")

    monkeypatch.setattr(late_records, "_read_store", ends_at_the_budget)
    monkeypatch.setattr(late_records, "STORE_BUDGET_S", 0.02)
    monkeypatch.setattr(late_records, "STORE_GRACE_S", 30.0)
    with pytest.raises(objects_store.QueryError):
        await late_records.late_cards(USER)


async def test_a_session_with_no_org_or_no_address_opens_no_session(monkeypatch) -> None:
    @asynccontextmanager
    async def refuse(*a: Any):
        raise AssertionError("a session opened")
        yield

    monkeypatch.setattr(late_records, "tenant_session", refuse)
    for who in (SimpleNamespace(email="ana@x.test", organization_id=None),
                SimpleNamespace(email="", organization_id=ORG)):
        assert await late_records.late_cards(who) == LateFound((), False)


def test_the_budgets_fit_in_the_limit_of_one_provider() -> None:
    parts = (late_records.STORE_BUDGET_S, late_records.STORE_GRACE_S, late_records.NAMES_BUDGET_S)
    assert parts == (1.0, 0.2, 0.5) and sum(parts) < feed.FEED_PROVIDER_TIMEOUT_S


def test_one_helper_holds_the_check_of_a_timer() -> None:
    """The bell and the late read share :func:`_open_timers`, with no copy."""
    for reader in (objects_store.timers_soon, objects_store.late_records):
        source = inspect.getsource(reader)
        assert "_open_timers(" in source
        for step in ("_bell_reach(", "maybe_hidden(", "check_rules_fit(", "_view("):
            assert step not in source, (reader.__name__, step)
    # The new module writes no SQL.
    module = inspect.getsource(late_records)
    assert "text(" not in module and "SELECT" not in module
