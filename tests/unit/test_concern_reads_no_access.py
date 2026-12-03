"""A concern moves the order of My Day, and never the set of cards (WS-63 PZ-57).

Spec: ``personalization.md`` §20.1 item 3 and the PZ-57 row of §20.3
(D235.1). "It changes ranking and tone, never access. A concern moves the
order of My Day and the lead of an answer. It never widens a read (D12)."

Hermetic, with a fake session that answers by org and member:

- R1 ``assistant_profile.member_concerns`` is the one reader. It gives the
  member's own concerns, and no concern of another member or of another
  org. With ``ASSISTANT_PROFILE_CONCERNS_ORGS`` off, or the profile off, or
  a bound tenant that is not the org, it gives nothing and sends no SQL.
- F1 ``GET /shell/feed`` (``feed.feed_answer``): the same member with and
  without a concern gets the same set of card ids, and a matched card moves
  up inside its group.
- F2 with the flag off, the answer is byte for byte the answer with no
  concern, and no session opens.
- F3 the concern of another member never changes this member's order.
- F4 a failed concern read keeps the order of ``feed_rank.order``.
- K1 ``feed_rank.by_concern`` adds no card, removes no card, and changes no
  card, and the order holds among the matched cards and among the rest.

- C1 the read cache keys on the flag: a flip misses at once, and with the
  flag off the key keeps its bytes.

R8, against a real Postgres (gated by ``_DB_GATE``): the reader, run
through the session of ``state.concerns``, gives member A's concern to A only, and
nothing to member B or to the same address in org B.
"""
from __future__ import annotations

import contextlib
import copy
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from acb_auth import UserContext, UserRole
from acb_auth.access import EffectiveAccess
from acb_common import assistant_profile as ap
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.shell import feed, feed_rank, handled, state

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

ORG = "11111111-1111-1111-1111-111111111111"
OTHER_ORG = "22222222-2222-2222-2222-222222222222"
ME = "me@pz57.test"
YOU = "you@pz57.test"
NOW = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
WORRY = "overdue invoices from Acme"


def _profile(*facts: tuple[str, str]) -> dict[str, Any]:
    return {"v": 1, "facts": [{"id": f"f{n}", "text": t, "kind": k, "source": "chat"}
                              for n, (t, k) in enumerate(facts)]}


class FakeDb:
    """A session that answers :data:`ap.READ_SQL` by ``(org, lower(member))``."""

    def __init__(self, rows: dict[tuple[str, str], dict[str, Any]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        self.calls.append((str(stmt), dict(params)))
        found = self.rows.get((params["org"], str(params["m"]).lower()))
        return SimpleNamespace(first=lambda: (json.dumps(found),) if found is not None else None)


ROWS = {
    (ORG, ME): _profile(("Travels every Friday", "routine")),
    (ORG, YOU): _profile(("Likes tea", "preference"), (WORRY, "concern")),
    (OTHER_ORG, ME): _profile(("Acme invoices", "concern")),
}
MINE = {**ROWS, (ORG, ME): _profile(("Travels every Friday", "routine"), (WORRY, "concern"))}


@pytest.fixture
def flags(monkeypatch):
    from acb_common import get_settings

    settings = get_settings()

    def _set(concerns: str = ORG, enabled: bool = True) -> None:
        monkeypatch.setattr(settings, "assistant_profile_concerns_orgs", concerns, raising=False)
        monkeypatch.setattr(settings, "assistant_profile_enabled", enabled, raising=False)
        monkeypatch.setattr(settings, "assistant_profile_orgs", "", raising=False)

    _set()
    return _set


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


# ── R1: the one reader ──────────────────────────────────────────────────────


class TestTheReader:
    async def test_it_gives_the_members_own_concerns_only(self, flags):
        db = FakeDb(MINE)
        with _tenant(ORG):
            mine = await ap.member_concerns(db, ORG, ME)
            yours = await ap.member_concerns(db, ORG, YOU)
            nobody = await ap.member_concerns(db, ORG, "nobody@pz57.test")
        assert mine == [WORRY]
        assert yours == [WORRY]  # YOU's own concern, never ME's plain fact
        assert nobody == []
        assert [p["m"] for _s, p in db.calls] == [ME, YOU, "nobody@pz57.test"]
        assert {s for s, _p in db.calls} == {ap.READ_SQL}
        assert {p["org"] for _s, p in db.calls} == {ORG}

    async def test_a_plain_fact_is_never_a_concern(self, flags):
        db = FakeDb(ROWS)
        with _tenant(ORG):
            assert await ap.member_concerns(db, ORG, ME) == []

    async def test_another_members_concern_never_reaches_me(self, flags):
        # YOU holds a concern, ME holds none: ME reads nothing.
        db = FakeDb(ROWS)
        with _tenant(ORG):
            assert await ap.member_concerns(db, ORG, ME) == []

    async def test_the_other_org_is_never_read(self, flags):
        # The bound tenant is ORG, so a call for OTHER_ORG reads nothing.
        db = FakeDb(ROWS)
        with _tenant(ORG):
            assert await ap.member_concerns(db, OTHER_ORG, ME) == []
        assert db.calls == []

    @pytest.mark.parametrize(("concerns", "enabled"), [
        ("", True), (OTHER_ORG, True), (ORG, False), ("not-a-uuid", True)])
    async def test_off_gives_nothing_and_sends_no_sql(self, flags, concerns, enabled):
        flags(concerns, enabled)
        db = FakeDb(MINE)
        with _tenant(ORG):
            assert await ap.member_concerns(db, ORG, ME) == []
        assert db.calls == []

    @pytest.mark.parametrize(("org", "member"), [("", ME), (None, ME), (ORG, ""), (ORG, None)])
    async def test_no_org_or_no_member_gives_nothing(self, flags, org, member):
        db = FakeDb(MINE)
        with _tenant(ORG):
            assert await ap.member_concerns(db, org, member) == []
        assert db.calls == []


# ── The feed ────────────────────────────────────────────────────────────────


def _card(sid: str, title: str, *, score: int, group: str = "needs_you",
          kind: str = "overdue", state_: str = "new") -> dict[str, Any]:
    return {
        "signal_id": sid, "app": "tasks", "kind": kind, "folded": [], "group": group,
        "score": score, "entity": {"type": "task", "id": sid.split(":")[-1], "label": title},
        "title": title, "why": "It is late.", "why_key": "late", "facts": {},
        "fingerprint": "fp", "urgent_at": None, "expires_at": None, "at": None,
        "href": "/projects?task=1", "acts": [], "state": state_,
    }


CARDS = [
    _card("tasks:1", "Book the offsite venue", score=90),
    _card("tasks:2", "Send the Acme invoice", score=70),
    _card("tasks:3", "Review the hiring plan", score=80),
    _card("tasks:4", "Plan the quarter", score=40, group="fyi", kind="stale_next"),
    _card("tasks:5", "Chase the open invoices", score=30, group="fyi", kind="stale_next"),
]


def _user(email: str = ME, org: str = ORG) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=EffectiveAccess(role_granted=frozenset({"feature:projects"})))


@pytest.fixture
def feed_run(monkeypatch):
    async def _cards(user, now=None, *, read=False):
        cards = copy.deepcopy(CARDS)
        return feed.FeedRun(cards, state.Applied(cards), [], {}, {}, [], NOW, ZoneInfo("UTC"),
                            {}, handled.HandledRun())

    monkeypatch.setattr(feed, "feed_cards", _cards)


@pytest.fixture
def sessions(monkeypatch):
    """The fake session of the state module. ``box["rows"]`` is what it reads."""
    box: dict[str, Any] = {"rows": ROWS, "opened": 0, "fail": False}

    @contextlib.asynccontextmanager
    async def _session(organization_id=None):
        box["opened"] += 1
        if box["fail"]:
            raise RuntimeError("down")
        yield FakeDb(box["rows"])

    monkeypatch.setattr(state, "_tenant_session", _session)
    return box


async def _answer(user: UserContext | None = None) -> dict[str, Any]:
    user = user or _user()
    with _tenant(str(user.organization_id)):
        return (await feed.feed_answer(user, 40)).body


def _ids(body: dict[str, Any]) -> list[str]:
    return [c["signal_id"] for c in body["cards"]]


class TestTheFeed:
    async def test_f1_a_concern_moves_the_order_and_never_the_set(
            self, flags, feed_run, sessions):
        plain = await _answer()
        sessions["rows"] = MINE
        watched = await _answer()
        assert set(_ids(plain)) == set(_ids(watched)) and len(_ids(watched)) == len(CARDS)
        assert _ids(plain) == ["tasks:1", "tasks:3", "tasks:2", "tasks:4", "tasks:5"]
        # "Acme" and "invoice" match: each moves up inside its own group.
        assert _ids(watched) == ["tasks:2", "tasks:1", "tasks:3", "tasks:5", "tasks:4"]
        assert watched["groups"] == plain["groups"]
        by_id = {c["signal_id"]: c for c in plain["cards"]}
        assert all(c == by_id[c["signal_id"]] for c in watched["cards"])

    async def test_f2_flag_off_is_byte_identical_and_opens_no_session(
            self, flags, feed_run, sessions):
        flags("")
        plain = await _answer()
        sessions["rows"] = MINE
        off = await _answer()
        assert json.dumps(off, sort_keys=True) == json.dumps(plain, sort_keys=True)
        assert sessions["opened"] == 0
        flags(ORG, enabled=False)
        assert json.dumps(await _answer(), sort_keys=True) == json.dumps(plain, sort_keys=True)

    async def test_f3_another_members_concern_never_moves_my_order(
            self, flags, feed_run, sessions):
        # YOU watches the Acme invoices. ME holds no concern.
        mine = await _answer(_user(ME))
        yours = await _answer(_user(YOU))
        assert _ids(mine) == ["tasks:1", "tasks:3", "tasks:2", "tasks:4", "tasks:5"]
        assert _ids(yours)[0] == "tasks:2" and set(_ids(yours)) == set(_ids(mine))
        # ME in the other org holds a concern there. It never reaches ORG.
        sessions["rows"] = {k: v for k, v in ROWS.items() if k != (ORG, YOU)}
        assert _ids(await _answer(_user(ME))) == _ids(mine)

    async def test_f4_a_failed_read_keeps_the_order(self, flags, feed_run, sessions):
        plain = await _answer()
        sessions["rows"], sessions["fail"] = MINE, True
        assert _ids(await _answer()) == _ids(plain)

    async def test_f5_a_failed_read_is_served_and_never_stored(
            self, flags, feed_run, sessions):
        """Review P2: one short fault never keeps the order without the
        concerns in the My Day cache."""
        user = _user()
        with _tenant(ORG):
            good = await feed.feed_answer(user, 40)
        sessions["fail"] = True
        with _tenant(ORG):
            failed = await feed.feed_answer(user, 40)
        assert good.storable is True and failed.storable is False


class TestTheCacheKey:
    def test_c1_the_key_moves_with_the_flag_only(self, flags):
        from gateway.routes.shell import cache

        user = _user()
        flags("")
        off = cache.features_hash(user)
        flags(OTHER_ORG)
        assert cache.features_hash(user) == off
        flags(ORG)
        assert cache.features_hash(user) != off


# ── K1: the order function ──────────────────────────────────────────────────


class TestByConcern:
    def test_the_same_cards_in_and_out(self):
        cards = feed_rank.order(copy.deepcopy(CARDS), 40)
        before = copy.deepcopy(cards)
        moved = feed_rank.by_concern(cards, [WORRY])
        assert sorted(map(id, moved)) == sorted(map(id, cards))
        assert cards == before  # no card changed, and the input list kept its order
        assert [c["signal_id"] for c in moved] != [c["signal_id"] for c in cards]

    def test_no_concern_word_gives_the_list_itself(self):
        cards = feed_rank.order(copy.deepcopy(CARDS), 40)
        assert feed_rank.by_concern(cards, []) is cards
        # Short words and common words name no topic.
        assert feed_rank.by_concern(cards, ["the", "watch this for me"]) is cards

    def test_the_group_and_the_seen_band_hold(self):
        cards = [_card("tasks:1", "Plan", score=90),
                 _card("tasks:2", "Acme call", score=10, state_="seen"),
                 _card("tasks:3", "Acme renewal", score=5, group="fyi", kind="stale_next")]
        ordered = feed_rank.order(cards, 40)
        moved = feed_rank.by_concern(ordered, ["Acme"])
        # A seen card stays below a new one, and an FYI card stays in FYI.
        assert [c["signal_id"] for c in moved] == ["tasks:1", "tasks:2", "tasks:3"]

    def test_the_order_holds_among_the_matched_cards(self):
        cards = [_card("tasks:1", "Plan", score=90),
                 _card("tasks:2", "Acme call", score=50),
                 _card("tasks:3", "Acme renewal", score=70)]
        moved = feed_rank.by_concern(feed_rank.order(cards, 40), ["acme"])
        assert [c["signal_id"] for c in moved] == ["tasks:3", "tasks:2", "tasks:1"]

    def test_a_plural_matches(self):
        topics = feed_rank.concern_words(["invoices"])
        assert feed_rank.matches_concern({"title": "Send the invoice", "why": ""}, topics)
        assert not feed_rank.matches_concern({"title": "Send the deck", "why": ""}, topics)


# ── R8: the reader against a real Postgres ──────────────────────────────────


@pytest.fixture
def ladder(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog with the concerns on for both orgs, and this
    module's rows removed after."""
    from acb_common import get_settings
    from sqlalchemy import text

    settings = get_settings()
    monkeypatch.setattr(settings, "assistant_profile_concerns_orgs",
                        f"{promoted.org_a},{promoted.org_b}", raising=False)
    monkeypatch.setattr(settings, "assistant_profile_enabled", True, raising=False)
    monkeypatch.setattr(settings, "assistant_profile_orgs", "", raising=False)
    made: list[str] = []
    promoted.made = made
    yield promoted
    with promoted.admin_engine.begin() as c:
        for email in made:
            c.execute(text("DELETE FROM user_settings WHERE lower(user_id) = :u"), {"u": email})


def _seed(ns: Any, org: str, email: str, profile: dict[str, Any]) -> None:
    from sqlalchemy import text

    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO user_settings (organization_id, user_id, assistant_profile) "
            "VALUES (CAST(:o AS uuid), :u, CAST(:p AS jsonb))"),
            {"o": org, "u": email, "p": json.dumps(profile)})


@_DB_GATE
async def test_r8_the_reader_gives_a_concern_to_its_member_only(ladder) -> None:
    from tests.unit._tenant_ladder import tenant_engine_scope

    tag = uuid.uuid4().hex[:8]
    a, b = f"a.{tag}@pz57.test", f"b.{tag}@pz57.test"
    ladder.made += [a, b]
    _seed(ladder, ladder.org_a, a, _profile(("Travels every Friday", "routine"),
                                            (WORRY, "concern")))
    _seed(ladder, ladder.org_a, b, _profile(("Likes tea", "preference")))
    _seed(ladder, ladder.org_b, b, _profile(("Acme invoices", "concern")))
    async with tenant_engine_scope(ladder.app_url.render_as_string(hide_password=False)):
        with _tenant(ladder.org_a):
            own = await state.concerns(_user(a, ladder.org_a))
            other = await state.concerns(_user(b, ladder.org_a))
            # B's org named while the bound tenant is org A: nothing.
            crossed = await state.concerns(_user(b, ladder.org_b))
        with _tenant(ladder.org_b):
            elsewhere = await state.concerns(_user(a, ladder.org_b))
            b_there = await state.concerns(_user(b, ladder.org_b))
    assert own == [WORRY]
    assert other == [] and crossed == [] and elsewhere == []
    # B's own concern in org B reads in org B only.
    assert b_there == ["Acme invoices"]


class TestTheWriteClearsMyDay:
    """Review P1: a profile write drops the member's cached My Day answer, so
    a concern added, edited or forgotten moves the order at once. Only for an
    org of the flag."""

    async def _write(self, monkeypatch, flags_on: bool) -> list[tuple[str, str]]:
        from gateway.routes.admin import assistant_profile as route
        from gateway.routes.shell import cache as feed_cache

        bumped: list[tuple[str, str]] = []

        async def _bump(org: Any, email: Any) -> None:
            bumped.append((str(org), str(email)))

        @contextlib.asynccontextmanager
        async def _session():
            yield object()

        async def _fn(db: Any) -> str:
            return "ok"

        monkeypatch.setattr(feed_cache, "bump_member_safe", _bump)
        monkeypatch.setattr(route, "_tenant_session", _session)
        monkeypatch.setattr(route, "concerns_for", lambda org: flags_on and org == ORG)
        with _tenant(ORG):
            assert await route._write(ME, "test", _fn) == "ok"
        return bumped

    async def test_a_write_bumps_the_members_my_day(self, monkeypatch):
        assert await self._write(monkeypatch, True) == [(ORG, ME)]

    async def test_flag_off_a_write_bumps_nothing(self, monkeypatch):
        assert await self._write(monkeypatch, False) == []
