"""SGN-4e (task 6948): the notice of a join by the mail domain, with no database.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.2 item 5. The provider is
``member_joins`` in ``gateway/routes/shell/needs.py``. The rows on a real database
are in ``test_domain_join_notice_r8.py``.

Mutations (each was run, and each turned this file red): the flag check after the
read, ``admin:members:read`` as the right, the name in the row, the kind in
``YIELDING_KINDS``, the kind out of ``OFF_WHATSAPP``, and ``NEUTRAL_TITLES`` empty.
"""
from __future__ import annotations

import asyncio
import inspect
import re
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("fastapi")

from acb_auth import EffectiveAccess, UserContext, UserRole, domain_join
from acb_common import get_settings
from gateway.brief import gather
from gateway.reach import classes, plan
from gateway.routes.shell import feed, feed_decide, feed_rank, needs, state

ORG = "11111111-1111-4111-8111-111111111111"
#: A fixed instant. The provider reads no clock.
NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
WHO = "arjun+x@acme.example"
SOURCE = "member_joins"
#: The roles of ``provision_org_roles`` that matter here.
OWNER = frozenset({"*"})
ADMIN = frozenset({"feature:*", "admin:members:read", "admin:members:manage"})
MANAGER = frozenset({"feature:*", "admin:members:read"})


def _user(granted: frozenset[str] = ADMIN) -> UserContext:
    return UserContext(email="admin@acme.example", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=EffectiveAccess(role_granted=granted))


def _row(n: int = 1, status: str = "active", email: str = WHO) -> dict[str, Any]:
    return {"id": f"u-{n}", "email": email, "status": status, "display_name": "Your CEO",
            "created_at": NOW - timedelta(hours=n)}


@pytest.fixture
def world(monkeypatch) -> Any:
    class World:
        def __init__(self) -> None:
            self.rows: list[dict[str, Any]] | Exception = [_row()]
            self.asked: list[tuple[str, int]] = []

    world = World()

    async def _lately(org_id: str, *, limit: int) -> list[dict[str, Any]]:
        world.asked.append((org_id, limit))
        if isinstance(world.rows, Exception):
            raise world.rows
        return world.rows

    monkeypatch.setattr(get_settings(), "domain_join_orgs", ORG, raising=False)
    monkeypatch.setattr(domain_join, "lately_joined", _lately)
    return world


def _run(user: UserContext) -> dict[str, Any]:
    run = asyncio.run(needs.run_providers(user, [needs.REGISTRY[SOURCE]], budget_s=5.0,
                                          timeout_s=5.0, event="shell.needs"))
    return needs.needs_answer(run, needs.DEFAULT_LIMIT)


@pytest.mark.parametrize("granted,state", [
    (OWNER, "ok"), (ADMIN, "ok"), (MANAGER, "absent"), (frozenset({"feature:*"}), "absent")])
def test_only_a_person_who_can_remove_a_member_gets_the_row(world, granted, state) -> None:
    answer = _run(_user(granted))
    assert answer["sources"][SOURCE] == state
    assert len(answer["items"]) == len(world.asked) == (1 if state == "ok" else 0)


@pytest.mark.parametrize("listed", ["", "22222222-2222-4222-8222-222222222222"])
def test_with_the_flag_off_the_source_is_absent_and_reads_nothing(world, monkeypatch, listed) -> None:
    monkeypatch.setattr(get_settings(), "domain_join_orgs", listed, raising=False)
    answer = _run(_user())
    assert answer["sources"] == {SOURCE: "absent"} and answer["items"] == []
    assert world.asked == []


def test_the_row_names_the_address_and_never_the_name(world) -> None:
    """The person chose the name, and "Your CEO" must not reach an admin as a fact."""
    (row,) = _run(_user())["items"]
    assert row == {
        "id": "member_joined:u-1", "app": "organization", "kind": "member_joined", "title": WHO,
        "detail": "Nobody approved this join.",
        "href": "/settings/members/arjun%2Bx%40acme.example",
        "at": (NOW - timedelta(hours=1)).isoformat(), "act": None, "act_ref": None}


def test_a_fault_reads_failed(world) -> None:
    world.rows = RuntimeError("no database")
    assert _run(_user())["sources"] == {SOURCE: "failed"}


def test_the_card_of_my_day_opens_the_person_and_has_no_other_act(world) -> None:
    world.rows = [_row(1), _row(2, "invited", "b@acme.example")]
    found = asyncio.run(needs.REGISTRY[SOURCE].run(_user()))
    first, second = found.signals()
    assert (first.signal_id, first.kind, first.title) == ("member_joined:u-1", "member_joined", WHO)
    assert [(a["label"], a["way"], a["href"]) for a in first.acts] == [
        ("Open member", "open", "/settings/members/arjun%2Bx%40acme.example")]
    line = feed._member_joined_line
    assert line(first.facts) == "Nobody approved this join."
    assert line(second.facts) == "Not in yet. Nobody approved this join."
    assert feed_rank.group(first.kind, first.facts, NOW, date(2026, 12, 30)) == "needs_you"
    # The clock changes the answer when the oldest row ends, and not before.
    assert datetime.fromisoformat(found.next_edge) == (
        NOW - timedelta(hours=2) + timedelta(days=domain_join.NOTICE_DAYS))
    world.rows = []
    assert asyncio.run(needs.REGISTRY[SOURCE].run(_user())).next_edge is None


def test_a_dismiss_on_my_day_lasts_when_the_person_gets_a_seat() -> None:
    key = "member_joined:u-1"
    assert re.match(state.SIGNAL_ID_PATTERN, "member_joined:9f1c2d3e-0000-4000-8000-000000000001")
    assert state.state_fp(key, {"member_state": "invited"}) == state.state_fp(
        key, {"member_state": "active"})


def test_a_full_bell_still_holds_the_newest_join() -> None:
    """A busy admin must see it. Nobody approved the join, so the kind never yields."""
    def _item(id: str, kind: str) -> dict[str, Any]:
        return {"id": id, "kind": kind, "at": NOW.isoformat()}

    full = [_item(f"tasks:{i}", "due_today") for i in range(15)]
    full += [_item(f"projects:{i}", "notification") for i in range(15)]
    ids = [i["id"] for i in needs._fit([*full, _item("member_joined:u-1", "member_joined")], 30)["items"]]
    assert ids[0] == "member_joined:u-1" and len(ids) == 30


def test_the_kind_stays_in_the_app() -> None:
    """The title is an address, so no message to WhatsApp, no mail and no push holds it."""
    assert classes.REACH_CLASS["member_joined"] == "none"
    assert plan.on_whatsapp([{"kind": "member_joined", "folded": []}]) == []
    assert gather.source_app("member_joined:u-1") == "member_joined"


def test_the_decide_model_reads_no_address(world) -> None:
    """``feed_decide.card_state`` sends the title of a card to a model."""
    (signal,) = asyncio.run(needs.REGISTRY[SOURCE].run(_user())).signals()
    card = {"app": signal.app, "kind": signal.kind, "title": signal.title,
            "facts": signal.facts, "entity": signal.entity, "href": signal.href}
    sent = feed_decide.card_state("c1", card, SimpleNamespace(one_thing=None))
    assert sent["facts"] == {"title": "A person joined by domain"}
    assert "arjun" not in str(sent)
    other = feed_decide.card_state("c1", {**card, "kind": "overdue"}, SimpleNamespace(one_thing=None))
    assert other["facts"]["title"] == WHO


def test_the_source_and_its_place() -> None:
    provider = needs.REGISTRY[SOURCE]
    assert (provider.needs, provider.gated, provider.admin) == (True, False, True)
    assert provider.permission == needs.REMOVE_RIGHT == "admin:members:manage"
    assert provider.kinds == {"member_joined"} and provider.app == "organization"
    order = sorted(needs.KIND_ORDER, key=needs.KIND_ORDER.__getitem__)
    assert order.index("member_joined") == order.index("server_down") + 1
    assert needs.NEWEST_FIRST["member_joined"] is True


def test_the_remove_route_asks_for_the_right_of_the_source() -> None:
    from gateway.routes.admin import members

    source = inspect.getsource(members)
    at = source.index('@router.delete("/members/{email}", ')
    assert f'require_permission("{needs.REMOVE_RIGHT}")' in source[at:at + 200]


def test_the_provider_writes_no_sql_and_no_log_line() -> None:
    source = inspect.getsource(needs._member_joins)
    for word in ("text(", "SELECT", "tenant_session(", "logger", "_log", "display_name"):
        assert word not in source
    assert "_log" not in inspect.getsource(domain_join.lately_joined)
