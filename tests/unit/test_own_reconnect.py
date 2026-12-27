"""OB-16a: the Reconnect rows of a member's own accounts, with no database.

Spec: ``project-docs/specs/onboarding.md`` §12.5. Task 1357. The R8 half is
``test_own_reconnect_r8.py``.

Fences: two registered needs sources with their gates, dark with the flag off and
with no read then. The words and the links of the rows. One app never hides the
rows of the other. No stored error in a row or in a card.
"""
from __future__ import annotations

import asyncio
import inspect
import json
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.shell", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from acb_common import env_guard, get_settings
from gateway import own_reconnect
from gateway.brief import gather
from gateway.reach import classes, plan
from gateway.routes.email.transport import accounts
from gateway.routes.shell import feed, feed_rank, needs

ORG = "11111111-1111-4111-8111-111111111111"
AT = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
SOURCES = ("own_mailboxes", "own_calendars")
MAILBOX = {"id": "A1", "address": "me@ob16.test", "at": AT}
CALENDAR = {"id": "c1", "address": "", "at": AT}


def _user(*perms: str) -> UserContext:
    return UserContext(email="Me@ob16.test", role=UserRole.EMPLOYEE,
                       access=build_access(list(perms)), organization_id=ORG)


BOTH = ("feature:email", "feature:tasks")


def _run(user: UserContext) -> Any:
    return asyncio.run(needs.run_providers(
        user, [needs.REGISTRY[s] for s in SOURCES], budget_s=5.0, timeout_s=5.0,
        event="shell.needs"))


def _bell(user: UserContext) -> dict[str, Any]:
    return needs.needs_answer(_run(user), needs.DEFAULT_LIMIT)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """The flags on, and two fake reads that record each call."""
    w = SimpleNamespace(asked=[], mail=[dict(MAILBOX)], calendars=[dict(CALENDAR)])

    async def _mail(user: UserContext) -> list[dict[str, Any]]:
        w.asked.append("email")
        if isinstance(w.mail, Exception):
            raise w.mail
        return w.mail

    async def _calendars(org: str, member: str) -> list[dict[str, Any]]:
        w.asked.append(("calendar", org, member))
        return w.calendars

    monkeypatch.setattr(get_settings(), "own_reconnect_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "calendar_sync_read", "*", raising=False)
    monkeypatch.setattr(get_settings(), "calendar_sync_members", "", raising=False)
    monkeypatch.setattr(accounts, "dead_mailboxes", _mail)
    monkeypatch.setattr(own_reconnect, "dead_calendars", _calendars)
    return w


@pytest.mark.parametrize(("source", "feature", "app"), [
    ("own_mailboxes", "email", "email"), ("own_calendars", "tasks", "calendar")])
def test_each_source_is_one_provider_with_the_gate_of_its_app(source, feature, app) -> None:
    p = needs.REGISTRY[source]
    assert (p.features, p.app, p.permission, p.admin, p.needs, p.gated) == (
        (feature,), app, None, False, True, False)
    assert p.kinds == {"connection_attention"}
    text = inspect.getsource(p.run)
    assert "tenant_session" not in text and "execute(" not in text


@pytest.mark.parametrize("value", ["", "22222222-2222-4222-8222-222222222222"])
def test_with_the_flag_off_both_are_absent_and_nothing_is_read(world, monkeypatch, value) -> None:
    monkeypatch.setattr(get_settings(), "own_reconnect_orgs", value, raising=False)
    answer = _bell(_user("*"))
    assert answer["sources"] == dict.fromkeys(SOURCES, "absent")
    assert answer["items"] == [] and world.asked == []


def test_the_flag_reads_a_list_and_a_star(monkeypatch) -> None:
    on = own_reconnect.own_reconnect_on
    monkeypatch.setattr(get_settings(), "own_reconnect_orgs", f" {ORG.upper()} ,x", raising=False)
    assert on(ORG) and not on("other")
    monkeypatch.setattr(get_settings(), "own_reconnect_orgs", "*", raising=False)
    assert on("other") and not on(None) and not on("")
    assert env_guard.is_platform_env("OWN_RECONNECT_ORGS")


def test_the_rows_hold_the_words_and_open_the_reconnect_screen(world) -> None:
    answer = _bell(_user(*BOTH))
    assert answer["sources"] == dict.fromkeys(SOURCES, "ok")
    assert world.asked == ["email", ("calendar", ORG, "me@ob16.test")]
    rest = {"kind": "connection_attention", "at": AT.isoformat(), "act": None, "act_ref": None}
    assert {i["id"]: i for i in answer["items"]} == {
        "own_account:email:a1": {
            **rest, "id": "own_account:email:a1", "app": "email", "title": "Reconnect your mailbox",
            "detail": "me@ob16.test: The sign-in ended, so new mail does not arrive.",
            "href": "/email?account=a1"},
        "own_account:calendar:c1": {
            **rest, "id": "own_account:calendar:c1", "app": "calendar",
            "title": "Reconnect your calendar",
            "detail": "The sign-in ended, so new events do not arrive.",
            "href": "/calendar?settings=1"}}


def test_a_member_gets_the_rows_of_the_apps_that_they_hold(world) -> None:
    only_mail = _bell(_user("feature:email"))
    assert only_mail["sources"] == {"own_mailboxes": "ok", "own_calendars": "absent"}
    only_calendar = _bell(_user("feature:tasks"))
    assert only_calendar["sources"] == {"own_mailboxes": "absent", "own_calendars": "ok"}
    assert [i["app"] for i in only_calendar["items"]] == ["calendar"]


def test_the_calendar_rows_need_the_calendar_sync(world, monkeypatch) -> None:
    """Off, the Reconnect button is not on the screen, so a row would open nothing."""
    monkeypatch.setattr(get_settings(), "calendar_sync_read", "", raising=False)
    assert _bell(_user(*BOTH))["sources"]["own_calendars"] == "absent"
    assert world.asked == ["email"]


def test_a_failed_read_of_one_app_keeps_the_rows_of_the_other(world) -> None:
    world.mail = RuntimeError("no database")
    answer = _bell(_user(*BOTH))
    assert answer["sources"] == {"own_mailboxes": "failed", "own_calendars": "ok"}
    assert [i["app"] for i in answer["items"]] == ["calendar"]


def test_my_day_has_a_card_with_one_reconnect_act(world) -> None:
    found = asyncio.run(needs.REGISTRY["own_mailboxes"].run(_user(*BOTH)))
    (card,) = found.signals()
    assert (card.signal_id, card.app, card.kind) == (
        "own_account:email:a1", "email", "connection_attention")
    assert card.title == "Reconnect your mailbox: me@ob16.test"
    assert [(a["label"], a["way"], a["href"]) for a in card.acts] == [
        ("Reconnect", "open", "/email?account=a1")]
    # A later failure has a later time, so a dismissed card comes back.
    assert card.facts["waiting_since"] == AT.isoformat()
    now = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)
    # The feed cache keeps an answer with this card for a minute at most, so the
    # card goes soon after the sign-in.
    edge = datetime.fromisoformat(found.next_edge)
    assert 0 < (edge - datetime.now(UTC)).total_seconds() <= 60
    assert feed_rank.group(card.kind, card.facts, now, date(2026, 12, 26)) == "needs_you"


def test_with_no_dead_account_the_feed_cache_keeps_its_life(world) -> None:
    world.mail = []
    found = asyncio.run(needs.REGISTRY["own_mailboxes"].run(_user(*BOTH)))
    assert found.next_edge is None and found.rows == []


def test_the_cut_keeps_the_row_when_the_bell_is_full() -> None:
    """An admin's row of the same kind yields to own work. This row is own work."""
    def _row(id: str, kind: str) -> dict[str, Any]:
        return {"id": id, "kind": kind, "at": AT.isoformat()}

    full = [_row(f"tasks:{i}", "due_today") for i in range(15)]
    full += [_row(f"projects:{i}", "notification") for i in range(15)]
    mine = _row("own_account:email:a1", "connection_attention")
    org = _row("integrations:link:tally:needs_pairing", "connection_attention")
    ids = [i["id"] for i in needs._fit([*full, org, mine], 30)["items"]]
    assert mine["id"] in ids and org["id"] not in ids and len(ids) == 30


def test_the_chat_brief_can_name_the_card() -> None:
    """A card that the brief cannot claim still uses one of its lines."""
    assert gather.source_app("own_account:email:a1") == "own_account"
    assert gather.source_app("own_account:calendar:c1") == "own_account"


def test_the_why_line_of_a_card_is_the_members_own() -> None:
    line = feed._attention_line
    assert line({"own": "email"}) == "The sign-in ended, so new mail does not arrive."
    assert line({"own": "calendar"}) == "The sign-in ended, so new events do not arrive."
    assert "needs an admin" in line({}), "the row of the org keeps its line"


def test_the_card_stays_in_the_app() -> None:
    card = {"kind": "connection_attention", "folded": []}
    assert classes.REACH_CLASS["connection_attention"] == "none"
    assert plan.on_whatsapp([card]) == []


async def test_the_reads_drop_the_stored_error(monkeypatch) -> None:
    """The error text can hold a URL of the provider with a code in it."""
    error = "Provider authentication failed: https://x.test/?code=SECRET"

    class _Db:
        async def __aenter__(self) -> _Db:
            return self

        async def __aexit__(self, *_a: object) -> None:
            return None

        async def execute(self, *_a: object) -> Any:
            return SimpleNamespace(fetchall=lambda: [SimpleNamespace(
                id="a1", email_address="me@ob16.test",
                sync_error=error, at=AT)])

    monkeypatch.setattr(accounts, "_tenant_session", lambda: _Db())
    rows = await accounts.dead_mailboxes(_user(*BOTH))
    assert rows == [{"id": "a1", "address": "me@ob16.test", "at": AT}]
    assert "SECRET" not in json.dumps(rows, default=str)
